"""Made-up data in the shape `gh api graphql` answers with (this repository is public: no real repo names)."""


def node(name, *, private=True, archived=False, pushed="2026-12-01T10:00:00Z", default="main",
         branches=None, prs=(), issues=0):
    branches = branches if branches is not None else {default: "a" * 40}
    return {
        "name": name,
        "isPrivate": private,
        "isArchived": archived,
        "pushedAt": pushed,
        "defaultBranchRef": {"name": default},
        "refs": {"nodes": [{"name": k, "target": {"oid": v}} for k, v in branches.items()]},
        "pullRequests": {"totalCount": len(prs),
                         "nodes": [{"number": n, "headRefName": head} for n, head in prs]},
        "issues": {"totalCount": issues},
    }


def page(nodes, cursor=None):
    return {"data": {"repositoryOwner": {"repositories": {
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
        "nodes": nodes,
    }}}}
