from policylens.answers import extract_gemini_text, parse_model_json


def test_extract_gemini_text_from_steps():
    data = {
        "steps": [
            {"type": "thought", "content": [{"text": "ignore"}]},
            {
                "type": "model_output",
                "content": [{"text": '{"refuse": false, "reason": "", "claims": []}', "type": "text"}],
            },
        ]
    }
    parsed = parse_model_json(extract_gemini_text(data))
    assert parsed["refuse"] is False
