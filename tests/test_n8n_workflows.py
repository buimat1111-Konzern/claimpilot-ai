"""n8n workflow exports and example payloads: static checks only (no n8n, no network)."""

import json
from datetime import date

import pytest

from claimpilot.documents import PROJECT_ROOT, list_case_ids
from claimpilot.intake import SUPPORTED_DOCUMENT_TYPES, IntakeRequest, IntakeStatus, validate_intake
from claimpilot.intake_api import HOST, PORT, ROUTES, DemoRequest

EXTENSION = PROJECT_ROOT / "extensions" / "n8n_intake"
WORKFLOWS = sorted((EXTENSION / "workflows").glob("*.json"))
API_BASE = f"http://{HOST}:{PORT}"
CONTRACT_FIELDS = set(IntakeRequest.model_fields)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def all_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from all_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from all_keys(item)


def nodes_of_type(workflow, node_type):
    return [node for node in workflow["nodes"] if node["type"] == f"n8n-nodes-base.{node_type}"]


def node_named(workflow, name):
    return next(node for node in workflow["nodes"] if node["name"] == name)


def test_both_workflows_are_exported():
    assert [path.name for path in WORKFLOWS] == ["claimpilot_mock_demo.json", "claims_intake.json"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_export_holds_no_credentials_and_no_instance_data(path):
    workflow = load(path)
    assert "credentials" not in set(all_keys(workflow))
    assert not {"id", "versionId", "meta"} & workflow.keys()
    assert not workflow.get("pinData")
    assert workflow["active"] is False
    text = path.read_text(encoding="utf-8").lower()
    for marker in ("x-api-key", "sk-ant", "anthropic", "authorization"):
        assert marker not in text


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_connections_point_to_existing_nodes(path):
    workflow = load(path)
    names = [node["name"] for node in workflow["nodes"]]
    assert len(names) == len(set(names))
    for source, outputs in workflow["connections"].items():
        assert source in names
        for output in outputs["main"]:
            assert all(target["node"] in names for target in output)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_http_nodes_call_only_the_local_adapter_and_route_errors(path):
    workflow = load(path)
    http_nodes = nodes_of_type(workflow, "httpRequest")
    assert http_nodes
    for node in http_nodes:
        parameters = node["parameters"]
        assert parameters["url"].startswith(API_BASE + "/")
        assert parameters["url"].removeprefix(API_BASE) in ROUTES
        assert parameters["method"] == "POST"
        assert parameters.get("authentication", "none") == "none"
        assert node["onError"] == "continueErrorOutput"
        success, error = workflow["connections"][node["name"]]["main"]
        assert success and error, "both the success and the error output must lead to a node"


def test_intake_form_and_mapper_match_the_contract():
    workflow = load(EXTENSION / "workflows" / "claims_intake.json")
    (trigger,) = nodes_of_type(workflow, "formTrigger")
    fields = trigger["parameters"]["formFields"]["values"]
    assert {field["fieldName"] for field in fields} == CONTRACT_FIELDS
    assert not any(field.get("requiredField") for field in fields)  # Python decides what is missing
    (checkboxes,) = [field for field in fields if field["fieldName"] == "document_types"]
    assert {option["option"] for option in checkboxes["fieldOptions"]["values"]} == set(SUPPORTED_DOCUMENT_TYPES)

    mapper = node_named(workflow, "Nur Vertragsfelder")
    assert {item["name"] for item in mapper["parameters"]["assignments"]["assignments"]} == CONTRACT_FIELDS
    assert not mapper["parameters"].get("includeOtherFields")  # drops submittedAt and formMode


def test_intake_switch_routes_every_status_and_endings_never_show_free_text():
    workflow = load(EXTENSION / "workflows" / "claims_intake.json")
    (switch,) = nodes_of_type(workflow, "switch")
    routed = {condition["rightValue"]
              for rule in switch["parameters"]["rules"]["values"]
              for condition in rule["conditions"]["conditions"]}
    assert routed == {status.value for status in IntakeStatus}
    assert switch["parameters"]["options"]["fallbackOutput"] == "extra"
    assert all(workflow["connections"][switch["name"]]["main"])

    endings = nodes_of_type(workflow, "form")
    assert len(endings) == 4
    for ending in endings:
        assert ending["parameters"]["operation"] == "completion"
        shown = json.dumps(ending["parameters"], ensure_ascii=False)
        assert "description" not in shown and "normalized" not in shown


def test_demo_workflow_sends_only_a_known_claim_id():
    workflow = load(EXTENSION / "workflows" / "claimpilot_mock_demo.json")
    chooser = node_named(workflow, "Demo-Fall wählen")
    assignments = chooser["parameters"]["assignments"]["assignments"]
    assert [item["name"] for item in assignments] == ["claim_id"]
    assert not chooser["parameters"].get("includeOtherFields")
    assert DemoRequest.model_validate({"claim_id": assignments[0]["value"]}).claim_id in list_case_ids()
    (http_node,) = nodes_of_type(workflow, "httpRequest")
    assert http_node["parameters"]["url"] == API_BASE + "/demo/run"


@pytest.mark.parametrize("name, expected", [
    ("intake_ready", IntakeStatus.READY_FOR_REVIEW),
    ("intake_incomplete", IntakeStatus.INCOMPLETE),
    ("intake_invalid", IntakeStatus.INVALID),
])
def test_example_payloads_give_the_documented_status(name, expected):
    request = IntakeRequest.model_validate(load(EXTENSION / "examples" / f"{name}.json"))
    assert validate_intake(request, today=date(2026, 12, 12)).intake_status == expected


def test_demo_example_is_a_valid_request():
    request = DemoRequest.model_validate(load(EXTENSION / "examples" / "demo_run.json"))
    assert request.claim_id in list_case_ids()
