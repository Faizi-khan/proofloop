from pathlib import Path


def test_dashboard_has_traceability_control():
    source = Path("templates/dashboard.html").read_text()
    assert "View Intelligence & Traceability" in source


def test_dashboard_calls_traceability_api():
    source = Path("templates/dashboard.html").read_text()
    assert "/traceability" in source


def test_dashboard_displays_traceability_results():
    source = Path("templates/dashboard.html").read_text()
    assert "chain_integrity" in source
    assert "human_approval_required" in source
    assert "traceOutput.textContent" in source
