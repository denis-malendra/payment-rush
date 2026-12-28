"""Read-only audit. Use gh locally or a dedicated project token in Actions."""
import json
import os
import subprocess
from pathlib import Path

standard = json.loads(Path(__file__).with_name("backlog-standard.json").read_text())
targets = {
    "news-app": ("organization", "endramal-org", 8),
    "bankplanner": ("organization", "endramal-org", 9),
    "payment-rush": ("user", "denis-malendra", 4),
}
query = """{
 OWNER(login:"LOGIN"){projectV2(number:NUMBER){
  fields(first:100){pageInfo{hasNextPage} nodes{
   ... on ProjectV2FieldCommon{name dataType isIssueField}
   ... on ProjectV2SingleSelectField{
    options{name} issueField{... on IssueFieldSingleSelect{options{name}}}
   }
  }}
  views(first:100){pageInfo{hasNextPage} nodes{name layout filter configuration{
   visibleFields(first:100){nodes{... on ProjectV2FieldCommon{name}}}
  }}}
 }}
}"""


def differences(project, labels, organization):
    if not project or any(project[k]["pageInfo"]["hasNextPage"] for k in ("fields", "views")):
        raise ValueError("Missing or incomplete project data")
    fields = {f["name"]: f for f in project["fields"]["nodes"]}
    views = {v["name"]: v for v in project["views"]["nodes"]}
    for key in ("Status", "Size", "Priority"):
        field = fields.get(key, {})
        shared = key == "Priority" and organization
        source = (field.get("issueField") or {}) if shared else field
        expected = standard["Organization priority" if shared else key]
        if [o["name"] for o in source.get("options", [])] != expected:
            yield key + " options or order"
    for name, kind in (("Estimate", "NUMBER"), ("Start date", "DATE"), ("Target date", "DATE")):
        if fields.get(name, {}).get("dataType") != kind:
            yield name + " missing or wrong type"
    for name, layout in standard["Views"].items():
        if views.get(name, {}).get("layout") != layout:
            yield name + " missing or different layout"
    if views.get("My items", {}).get("filter") != "assignee:@me":
        yield "My items filter"
    if "Backlog" in views:
        view = views["Backlog"]
        if view.get("filter"):
            yield "Backlog filter"
        if [f["name"] for f in view["configuration"]["visibleFields"]["nodes"]] != standard["Backlog columns"]:
            yield "Backlog card fields or order"
    for label in sorted(set(standard["Labels"]) - set(labels)):
        yield "Missing label " + label


def main():
    repo = os.environ.get("GITHUB_REPOSITORY", Path(__file__).resolve().parents[1].name)
    name = repo.split("/")[-1]
    owner, login, number = targets[name]
    if "/" in repo and repo != login + "/" + name:
        raise ValueError("Unexpected repository")
    env = os.environ.copy()
    token = env.pop("PROJECT_TOKEN", "")
    labels = subprocess.check_output(
        ["gh", "api", "--paginate", f"repos/{login}/{name}/labels?per_page=100", "--jq", ".[].name"],
        env=env, text=True,
    ).splitlines()
    if token:
        env["GH_TOKEN"] = token
    elif env.get("GITHUB_ACTIONS"):
        raise ValueError("Missing project read credential")
    document = query.replace("OWNER", owner).replace("LOGIN", login).replace("NUMBER", str(number))
    result = json.loads(subprocess.check_output(["gh", "api", "graphql", "-f", "query=" + document], env=env))
    if result.get("errors"):
        raise ValueError("Project read failed")
    errors = list(differences(result["data"][owner]["projectV2"], labels, owner == "organization"))
    if errors:
        raise SystemExit("Backlog differences\n" + "\n".join(errors))
    print("Backlog settings match the repository standard")


if __name__ == "__main__":
    main()
