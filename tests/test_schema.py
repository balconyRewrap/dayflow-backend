from drf_spectacular.generators import SchemaGenerator


def test_android_session_request_bodies_match_runtime_serializers():
    schema = SchemaGenerator().get_schema(public=True)
    for path, serializer in (
        ("/api/v1/sessions/self-reports", "SelfReportInput"),
        ("/api/v1/sessions/{session_id}/finish", "FinishInput"),
        ("/api/v1/sessions/{session_id}/cancel", "CancelInput"),
    ):
        post = schema["paths"][path]["post"]
        assert post["requestBody"]["content"]["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{serializer}"
        }
        assert any(
            parameter["name"] == "Idempotency-Key"
            and parameter["in"] == "header"
            and parameter["required"]
            for parameter in post["parameters"]
        )
        if serializer in ("SelfReportInput", "FinishInput"):
            request = schema["components"]["schemas"][serializer]
            preserve = request["properties"]["preserve_remaining"]
            assert preserve["type"] == "boolean"
            assert "at commit" in preserve["description"]
            assert "preserve_remaining" not in request["required"]


def test_android_account_deletion_schema_explains_required_confirmation():
    operation = SchemaGenerator().get_schema(public=True)["paths"]["/api/v1/me"][
        "delete"
    ]
    assert "application/json" in operation["description"]
    assert "confirm set to true" in operation["description"]
    assert "current account password" in operation["description"]
    assert "204" in operation["responses"]
