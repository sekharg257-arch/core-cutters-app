"""Local diagnostic summary derived from stored anomaly and sensor-health results."""

from typing import Any


def _build_local_advisory(
    node_id: str,
    packet: dict[str, Any],
) -> dict[str, Any]:
    risk = packet.get("risk_level", "INSUFFICIENT_DATA")
    score = packet.get("anomaly_score")
    exp = packet.get("explainability", {})
    top = exp.get("top_contributors", [])
    cross = exp.get("cross_node", {})
    offline = exp.get("offline_sensors", [])
    faults = exp.get("fault_sensors", [])
    is_sim = packet.get("is_simulated", True)

    actions: list[str] = []
    if risk == "CRITICAL":
        actions.append("Treat as high-priority condition: verify ventilation airflow and inspect affected zone immediately.")
        actions.append("Cross-check Node 1 and Node 2 buzzer/LED local indicators and log operator acknowledgement.")
    elif risk == "WARNING":
        actions.append("Inspect the top contributing sensor channel(s) and monitor trend over the next 3–5 minutes.")
    elif risk == "SAFE":
        actions.append("All active sensors are within normal learned baseline; continue routine monitoring.")
    else:
        actions.append("Wait for at least 10 baseline packets before anomaly scoring activates.")

    if offline:
        actions.append(f"Hardware offline ({', '.join(offline)}): excluded from scoring until physical replacement.")
    if faults:
        actions.append(f"Sensor fault ({', '.join(faults)}): check wiring, power rail, and ADC saturation.")
    if cross.get("correlated"):
        actions.append("Multi-node correlation active: anomaly spans both monitoring locations.")

    contrib_txt = "; ".join(c.get("summary", "") for c in top[:3]) if top else "No elevated channels."
    score_txt = f"{score:.1f}/100" if isinstance(score, (int, float)) else "N/A"
    sim_tag = "[SIMULATED DATA] " if is_sim else "[LIVE HARDWARE] "

    answer = (
        f"{sim_tag}{node_id.upper()} Risk={risk} (Ensemble Score: {score_txt}). "
        f"Key drivers: {contrib_txt} "
        f"Cross-node status: {cross.get('summary', 'N/A')}."
    )

    return {
        "mode": "local_deterministic",
        "provider": "Local diagnostic summary (no external AI service)",
        "advisory": answer,
        "recommended_actions": actions,
        "disclaimer": exp.get("disclaimer", ""),
    }


async def generate_ai_advisory(
    node_id: str,
    packet: dict[str, Any],
    question: str | None = None,
) -> dict[str, Any]:
    """Return a local explanation (or optional configured LLM advisory)."""
    res = _build_local_advisory(node_id, packet)
    if question:
        res["advisory"] = f"{res['advisory']} (Query: {question})"
    return res
