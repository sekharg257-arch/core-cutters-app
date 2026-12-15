"""Hybrid Gemini AI + local deterministic diagnostic advisor with 30s per-node caching."""

import json
import time
from typing import Any

import httpx

from .config import get_settings
from .rag_engine import retrieve_sops


GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
_DIAGNOSIS_CACHE: dict[tuple[int, str], tuple[float, dict[str, Any]]] = {}


def reset_ai_cache() -> None:
    """Clear per-node AI diagnosis cache (primarily for tests)."""
    _DIAGNOSIS_CACHE.clear()


def _strip_code_fences(raw_text: str) -> str:
    txt = raw_text.strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def _build_sop_query(node_id: str, packet: dict[str, Any], question: str | None) -> str:
    exp = packet.get("explainability", {})
    top = exp.get("top_contributors", [])
    feats = " ".join(str(c.get("feature", "")) for c in top[:3])
    faults = " ".join(str(f) for f in exp.get("fault_sensors", []))
    risk = str(packet.get("risk_level", ""))
    return f"{node_id} {risk} {feats} {faults} {question or ''}".strip()


def _build_local_advisory(
    node_id: str,
    packet: dict[str, Any],
    question: str | None = None,
    citations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    risk = packet.get("risk_level", "INSUFFICIENT_DATA")
    score = packet.get("anomaly_score")
    exp = packet.get("explainability", {})
    top = exp.get("top_contributors", [])
    cross = exp.get("cross_node", {})
    offline = exp.get("offline_sensors", [])
    faults = exp.get("fault_sensors", [])
    prec = exp.get("precursor_dynamics", {})
    hri = exp.get("hri_worker_assessment", {})
    rf_prob = exp.get("rf_probability")
    rf_cls = exp.get("rf_predicted_class", risk)
    is_sim = packet.get("is_simulated", True)

    actions: list[str] = []
    if risk == "CRITICAL":
        actions.append("Treat as high-priority condition: verify ventilation airflow and inspect affected zone immediately.")
        actions.append("Cross-check Node 1 and Node 2 buzzer/LED local indicators and log operator acknowledgement.")
    elif risk == "WARNING":
        actions.append("Inspect the top contributing sensor channel(s) and monitor trend over the next 3-5 minutes.")
    elif risk == "SAFE":
        actions.append("All active sensors are within normal learned baseline; continue routine monitoring.")
    else:
        actions.append("Wait for at least 10 baseline packets before anomaly scoring activates.")

    if prec.get("precursor_active"):
        actions.append(str(prec.get("summary") or "Sustained 5m/15m precursor acceleration active."))
    if hri.get("compound_hazards"):
        actions.extend(hri.get("recommended_actions", [])[:2])
    if offline:
        actions.append(f"Hardware offline ({', '.join(offline)}): excluded from scoring until physical replacement.")
    if faults:
        actions.append(f"Sensor fault ({', '.join(faults)}): check wiring, power rail, and ADC saturation.")
    if cross.get("correlated"):
        actions.append("Multi-node correlation active: anomaly spans both monitoring locations.")

    contrib_txt = "; ".join(c.get("summary", "") for c in top[:3]) if top else "No elevated channels."
    score_txt = f"{score:.1f}/100" if isinstance(score, (int, float)) else "N/A"
    rf_txt = f"RF={rf_cls} ({rf_prob * 100:.0f}%)" if isinstance(rf_prob, (int, float)) else "RF=N/A"
    sim_tag = "[SIMULATED DATA] " if is_sim else "[LIVE HARDWARE] "

    if faults:
        fault_likelihood = f"High ({', '.join(faults)} flagged FAULT in sensor health check)"
    elif risk == "SAFE":
        fault_likelihood = "Low (all active channels within physical & statistical bounds)"
    else:
        fault_likelihood = "Low-Moderate (multi-channel statistical elevation; verify physical readings)"

    root_cause = (
        f"{contrib_txt} ({rf_txt}, Fused Score: {score_txt}). "
        f"Cross-node: {cross.get('summary', 'N/A')}."
    )
    severity_assessment = f"{risk} (Fused Risk {score_txt}, {rf_txt})"
    advisory = f"{sim_tag}{node_id.upper()} Risk={risk} (Score: {score_txt}, {rf_txt}). Key drivers: {contrib_txt}"
    if question:
        advisory = f"{advisory} (Query: {question})"

    return {
        "mode": "local_deterministic",
        "provider": "local_fallback",
        "model": "local-deterministic",
        "model_used": "local-deterministic",
        "root_cause": root_cause,
        "sensor_fault_likelihood": fault_likelihood,
        "severity_assessment": severity_assessment,
        "advisory": advisory,
        "recommended_actions": actions,
        "citations": citations or [],
        "cached": False,
        "disclaimer": exp.get("disclaimer", ""),
    }


def _build_gemini_prompt_payload(
    node_id: str,
    packet: dict[str, Any],
    recent_packets: list[dict[str, Any]] | None,
    question: str | None,
    citations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    exp = packet.get("explainability", {})
    trend = []
    for p in (recent_packets or [])[-10:]:
        rd = p.get("readings", {})
        trend.append(
            {
                "timestamp": p.get("timestamp"),
                "risk_level": p.get("risk_level"),
                "fused_score": p.get("anomaly_score"),
                "mq4_adc": rd.get("mq4_adc"),
                "mq2_adc": rd.get("mq2_adc"),
                "mq135_adc": rd.get("mq135_adc"),
                "piezo_adc": rd.get("piezo_adc"),
                "hx711_raw": rd.get("hx711_raw"),
                "distance_cm": rd.get("distance_cm"),
                "tilt_detected": rd.get("tilt_detected"),
            }
        )

    return {
        "node_id": node_id,
        "is_simulated": packet.get("is_simulated", True),
        "timestamp": packet.get("timestamp"),
        "latest_calibrated_telemetry": packet.get("readings", {}),
        "hybrid_ml_scores": {
            "risk_level": packet.get("risk_level"),
            "fused_risk_score": exp.get("fused_risk_score", packet.get("anomaly_score")),
            "unsupervised_anomaly_score": exp.get("anomaly_score"),
            "rf_probability": exp.get("rf_probability"),
            "rf_predicted_class": exp.get("rf_predicted_class"),
            "confidence_pct": exp.get("confidence"),
            "noise_filtered_channels": exp.get("noise_filtered_channels", []),
        },
        "top_contributing_sensors": exp.get("top_contributors", [])[:4],
        "precursor_dynamics": exp.get("precursor_dynamics", {}),
        "hri_worker_assessment": exp.get("hri_worker_assessment", {}),
        "sensor_health_flags": packet.get("health", {}).get("sensors", {}),
        "trend_10_frames": trend,
        "cited_mining_sops": citations or [],
        "operator_question": question,
    }


async def _call_gemini_api(
    api_key: str,
    model: str,
    summary_payload: dict[str, Any],
) -> dict[str, Any]:
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    system_instruction = (
        "You are an underground mine safety and sensor diagnostics advisor. "
        "Analyze the structured telemetry JSON and return ONLY valid JSON with keys: "
        "root_cause (string), sensor_fault_likelihood (string), "
        "recommended_actions (array of 2-5 concise actionable operator strings), "
        "severity_assessment (string). Do not fabricate readings; distinguish simulated vs live data; "
        "quote ONLY statutory CMR 2017 limits explicitly present in cited_mining_sops and label experimental predictions clearly."
    )
    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [
            {
                "role": "user",
                "parts": [{"text": json.dumps(summary_payload)}],
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
            "maxOutputTokens": 512,
        },
    }
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=body,
        )
        resp.raise_for_status()
        data = resp.json()

    text = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(_strip_code_fences(text))
    if not isinstance(parsed, dict):
        raise ValueError("Gemini response JSON is not an object.")

    actions = parsed.get("recommended_actions") or []
    if not isinstance(actions, list):
        actions = [str(actions)]
    return {
        "root_cause": str(parsed.get("root_cause") or "Multi-sensor telemetry evaluation completed."),
        "sensor_fault_likelihood": str(parsed.get("sensor_fault_likelihood") or "Low"),
        "recommended_actions": [str(a) for a in actions if str(a).strip()][:6],
        "severity_assessment": str(parsed.get("severity_assessment") or "Unknown"),
    }


async def generate_ai_advisory(
    node_id: str,
    packet: dict[str, Any],
    question: str | None = None,
    recent_packets: list[dict[str, Any]] | None = None,
    org_id: int = 1,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return Gemini AI diagnosis (with 30s per-node cache) or safe local deterministic fallback."""
    settings = get_settings()
    cache_ttl = max(0, int(settings.ai_diagnosis_cache_seconds))
    cache_key = (org_id, node_id)

    if not force_refresh and not question and cache_ttl > 0:
        cached_entry = _DIAGNOSIS_CACHE.get(cache_key)
        if cached_entry is not None:
            cached_at, cached_payload = cached_entry
            if (time.monotonic() - cached_at) < cache_ttl:
                out = dict(cached_payload)
                out["cached"] = True
                return out

    citations = retrieve_sops(_build_sop_query(node_id, packet, question), top_k=3)
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        result = _build_local_advisory(node_id, packet, question=question, citations=citations)
    else:
        summary_payload = _build_gemini_prompt_payload(
            node_id, packet, recent_packets, question, citations=citations
        )
        try:
            gemini_res = await _call_gemini_api(api_key, settings.gemini_model, summary_payload)
            sim_tag = "[SIMULATED DATA] " if packet.get("is_simulated", True) else "[LIVE HARDWARE] "
            advisory = (
                f"{sim_tag}{node_id.upper()} {gemini_res['severity_assessment']} — "
                f"{gemini_res['root_cause']}"
            )
            result = {
                "mode": "live_llm",
                "provider": "gemini",
                "model": settings.gemini_model,
                "model_used": settings.gemini_model,
                "root_cause": gemini_res["root_cause"],
                "sensor_fault_likelihood": gemini_res["sensor_fault_likelihood"],
                "severity_assessment": gemini_res["severity_assessment"],
                "advisory": advisory,
                "recommended_actions": gemini_res["recommended_actions"] or ["Continue monitoring sensor channels."],
                "citations": citations,
                "cached": False,
                "disclaimer": packet.get("explainability", {}).get("disclaimer", ""),
            }
        except Exception:
            # Graceful fallback on HTTP 429, timeout, network outage, or invalid response
            result = _build_local_advisory(node_id, packet, question=question, citations=citations)

    if not question and cache_ttl > 0:
        _DIAGNOSIS_CACHE[cache_key] = (time.monotonic(), dict(result))

    return result


async def generate_copilot_chat(
    question: str,
    node_id: str,
    latest_packet: dict[str, Any] | None,
    recent_packets: list[dict[str, Any]] | None,
    open_alerts_count: int,
) -> dict[str, Any]:
    """Natural-language RAG safety copilot grounded in CMR 2017/DGMS SOPs and live telemetry."""
    settings = get_settings()
    sop_query = question
    if latest_packet is not None:
        sop_query = _build_sop_query(node_id, latest_packet, question)
    citations = retrieve_sops(sop_query, top_k=3)

    context_summary = (
        f"{node_id.upper()} Risk={latest_packet.get('risk_level')} "
        f"(Score={latest_packet.get('anomaly_score')}) • Open Alerts={open_alerts_count}"
        if latest_packet is not None
        else f"No telemetry yet for {node_id}; Open Alerts={open_alerts_count}"
    )

    api_key = (settings.gemini_api_key or "").strip()
    if api_key:
        try:
            url = f"{GEMINI_API_BASE}/{settings.gemini_model}:generateContent"
            prompt_obj = {
                "question": question,
                "context_summary": context_summary,
                "latest_telemetry": latest_packet.get("readings") if latest_packet else {},
                "recent_trend": [
                    {
                        "ts": p.get("timestamp"),
                        "risk": p.get("risk_level"),
                        "score": p.get("anomaly_score"),
                    }
                    for p in (recent_packets or [])[-10:]
                ],
                "cited_sops": citations,
            }
            body = {
                "systemInstruction": {
                    "parts": [
                        {
                            "text": (
                                "You are the CORE CUTTERS Underground Mine Safety Copilot. "
                                "Answer the operator's question concisely using the live telemetry and "
                                "the cited CMR 2017 / DGMS SOPs. Cite SOP IDs where relevant, never "
                                "invent statutory CMR/DGMS limits not present in cited_sops, and never treat raw ADC counts as calibrated ppm."
                            )
                        }
                    ]
                },
                "contents": [{"role": "user", "parts": [{"text": json.dumps(prompt_obj)}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 400},
            }
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()
            answer = str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()
            return {
                "answer": answer,
                "citations": citations,
                "provider": "gemini",
                "model_used": settings.gemini_model,
                "mode": "live_llm",
                "context_summary": context_summary,
            }
        except Exception:
            pass

    # Deterministic RAG-grounded fallback answer
    top_sop = citations[0] if citations else None
    sop_txt = (
        f"Per {top_sop['source']} ({top_sop['id']}): {top_sop['content']}"
        if top_sop
        else "No matching SOP found."
    )
    return {
        "answer": f"Live Status: {context_summary}. {sop_txt}",
        "citations": citations,
        "provider": "local_fallback",
        "model_used": "local-rag-bm25",
        "mode": "local_deterministic",
        "context_summary": context_summary,
    }
