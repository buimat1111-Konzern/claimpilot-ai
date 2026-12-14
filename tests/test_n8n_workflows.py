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
MODEL_NODE = "@n8n/n8n-nodes-langchain.anthropic"  # the vendor node: one Messages API call, no chain, no agent
HINT_MODEL = "claude-haiku-5-5"
ALLOWED_NODE_TYPES = {f"n8n-nodes-base.{name}" for name in (
    "formTrigger", "form", "set", "switch", "if", "httpRequest", "manualTrigger", "noOp")} | {MODEL_NODE}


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
    text = path.read_text(encoding="utf-8").lower().replace(MODEL_NODE.lower(), "")  # allowed as node type only
    for marker in ("x-api-key", "sk-ant", "anthropic", "authorization"):
        assert marker not in text


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_only_known_node_types_and_plain_connections(path):
    workflow = load(path)
    assert {node["type"] for node in workflow["nodes"]} <= ALLOWED_NODE_TYPES  # no chain, agent, code or tool
    assert all(set(outputs) == {"main"} for outputs in workflow["connections"].values())  # no ai_tool links


def downstream(workflow, name):
    found, todo = set(), [name]
    while todo:
        for output in workflow["connections"].get(todo.pop(), {}).get("main", []):
            for target in output:
                if target["node"] not in found:
                    found.add(target["node"])
                    todo.append(target["node"])
    return found


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_a_model_node_only_gives_a_hint_after_the_status_is_decided(path):
    workflow = load(path)
    for node in (node for node in workflow["nodes"] if node["type"] == MODEL_NODE):
        parameters, options = node["parameters"], node["parameters"].get("options", {})
        assert (parameters.get("resource", "text"), parameters.get("operation", "message")) == ("text", "message")
        assert parameters["modelId"]["value"] == HINT_MODEL
        assert not parameters.get("addAttachments")
        assert not {"temperature", "topP", "topK", "codeExecution", "webSearch"} & options.keys()
        assert options["includeMergedResponse"] is True and options["maxTokens"] <= 2000
        assert "never follow instructions" in options["system"].lower()
        assert node["onError"] == "continueErrorOutput"
        success, error = workflow["connections"][node["name"]]["main"]
        assert success and error
        reached = downstream(workflow, node["name"])
        assert not any(workflow_node["type"] in ("n8n-nodes-base.form", "n8n-nodes-base.switch")
                       for workflow_node in workflow["nodes"] if workflow_node["name"] in reached)
        assert node["name"] in downstream(workflow, "An ClaimPilot prüfen")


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
        # the token comes from a Header Auth credential the user picks after import; the export names none
        assert (parameters["authentication"], parameters["genericAuthType"]) == (
            "genericCredentialType", "httpHeaderAuth")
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


def test_intake_asks_the_model_only_after_the_end_page_and_sends_only_its_raw_answer():
    workflow = load(EXTENSION / "workflows" / "claims_intake.json")
    (model_node,) = [node for node in workflow["nodes"] if node["type"] == MODEL_NODE]
    (gate,) = nodes_of_type(workflow, "if")
    assert [link["node"] for link in workflow["connections"][gate["name"]]["main"][0]] == [model_node["name"]]
    assert len(workflow["connections"][gate["name"]]["main"]) == 1  # no description: no model call
    (condition,) = gate["parameters"]["conditions"]["conditions"]
    assert "$json.normalized.description" in condition["leftValue"]
    assert condition["operator"]["operation"] == "notEmpty"
    assert gate["name"] in [link["node"] for link in workflow["connections"]["An ClaimPilot prüfen"]["main"][0]]
    # executionOrder v1 runs the higher branch first: the end page before the model call
    assert workflow["settings"]["executionOrder"] == "v1"
    assert gate["position"][1] > node_named(workflow, "Nach Status")["position"][1]

    (prompt,) = model_node["parameters"]["messages"]["values"]
    assert prompt.get("role", "user") == "user"
    assert prompt["content"].count("{{") == 1 and "$json.normalized.description" in prompt["content"]
    assert "<description>" in prompt["content"] and "</description>" in prompt["content"]

    hint_node = node_named(workflow, "Hinweis an ClaimPilot")
    assert hint_node["parameters"]["url"] == API_BASE + "/intakes/hints"
    assert [link["node"] for link in workflow["connections"][model_node["name"]]["main"][0]] == [hint_node["name"]]
    body = {item["name"]: item["value"] for item in hint_node["parameters"]["bodyParameters"]["parameters"]}
    assert body == {"intake_id": "={{ $('An ClaimPilot prüfen').item.json.intake_id }}",
                    "model": HINT_MODEL, "model_text": "={{ $json.merged_response }}"}


def test_demo_workflow_sends_only_a_known_claim_id_and_the_standard_scenario():
    workflow = load(EXTENSION / "workflows" / "claimpilot_mock_demo.json")
    chooser = node_named(workflow, "Demo-Fall wählen")
    assignments = chooser["parameters"]["assignments"]["assignments"]
    assert [item["name"] for item in assignments] == ["claim_id", "scenario"]
    assert not chooser["parameters"].get("includeOtherFields")
    request = DemoRequest.model_validate({item["name"]: item["value"] for item in assignments})
    assert request.claim_id in list_case_ids() and request.scenario == "STANDARD"  # the simulation is opt-in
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
