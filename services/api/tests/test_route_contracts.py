from collections import defaultdict

from app.main import (
    app,
    concepts_router,
    imports_router,
    lookup_router,
    papers_router,
    rag_router,
    study_router,
    workflows_router,
)
from fastapi.routing import APIRoute


def test_no_duplicate_api_routes():
    """Prevent one feature router from shadowing another."""
    routers = (
        imports_router,
        lookup_router,
        papers_router,
        concepts_router,
        rag_router,
        study_router,
        workflows_router,
    )

    signatures = defaultdict(list)

    for router in routers:
        for route in router.routes:
            if isinstance(route, APIRoute):
                for method in route.methods:
                    signatures[(method, route.path_format)].append(
                        f"{route.endpoint.__module__}."
                        f"{route.endpoint.__name__}"
                    )

    assert signatures, "No API routes were inspected."

    duplicates = {
        signature: handlers
        for signature, handlers in signatures.items()
        if len(handlers) > 1
    }

    assert not duplicates, f"Duplicate API routes: {duplicates}"


def test_jargon_generation_and_persistence_contracts():
    """Keep generated explanations separate from saved records."""
    paths = app.openapi()["paths"]

    generation = paths["/papers/{paper_id}/jargon/explain"]["post"]
    persistence = paths["/papers/{paper_id}/jargon"]["post"]

    generation_request = generation["requestBody"]["content"][
        "application/json"
    ]["schema"]

    persistence_request = persistence["requestBody"]["content"][
        "application/json"
    ]["schema"]

    assert generation_request["$ref"].endswith("/JargonRequest")
    assert persistence_request["$ref"].endswith("/JargonWrite")

    assert "200" in generation["responses"]
    assert "201" in persistence["responses"]

    generation_response = generation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]

    persistence_response = persistence["responses"]["201"]["content"][
        "application/json"
    ]["schema"]

    assert generation_response["$ref"].endswith("/JargonResponse")
    assert persistence_response["$ref"].endswith("/JargonRead")
