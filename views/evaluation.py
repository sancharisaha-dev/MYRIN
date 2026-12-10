import streamlit as st

from schemas.mirror import MODE_LABELS
from views.memory import request

AGREEMENT = {"match": "Match", "partial": "Partial match", "miss": "Miss"}

RELEVANCE = {
    "relevant": "Relevant",
    "partly_relevant": "Partly relevant",
    "irrelevant": "Irrelevant",
}


def rerun_with_notice(message: str):
    st.session_state["evaluation_notice"] = message
    st.rerun()


def new_trial(base_url: str):
    scenarios = request(base_url, "GET", "/evaluation/scenarios")
    if not scenarios:
        return

    st.caption("Write your own answer first. Your answer stays local while Mirror runs the scenario.")
    groups = list(dict.fromkeys(item["group"] for item in scenarios))
    group = st.selectbox("Scenario group", groups)
    choices = {item["id"]: item for item in scenarios if item["group"] == group}
    key = st.selectbox("Scenario", list(choices), format_func=lambda key: choices[key]["question"][:100])
    item = choices[key]

    st.caption(MODE_LABELS[item["mode"]])
    st.text(item["question"])

    with st.form(f"evaluation_answer_{key}"):
        answer = st.text_area("What would you actually think, say, or do?", max_chars=4000)
        if st.form_submit_button("Save my answer", type="primary"):
            if not answer.strip():
                st.error("Write your answer before creating the trial.")
                return

            trial = request(base_url, "POST", "/evaluation/trials", data={
                "scenario_id": key,
                "answer": answer,
            })
            if trial:
                st.session_state["evaluation_recent_trial"] = trial["id"]
                rerun_with_notice("Answer saved. Go to Compare and review to generate the prediction.")


def draw_prediction(trial: dict):
    prediction = trial["prediction"]
    left, right = st.columns(2)

    with left:
        st.subheader("Your answer")
        st.text(trial["answer"])

    with right:
        st.subheader("Twin prediction")
        st.caption(f"Confidence · {prediction['confidence'].capitalize()}")
        if trial["model"]:
            st.caption(f"Model setting · {trial['model']}")

        if prediction["status"] == "prediction":
            st.text(prediction["likely_response"])
            if prediction["perspective"] != prediction["likely_response"]:
                st.text(prediction["perspective"])
            st.caption("Why the twin gave this answer")
            st.text(prediction["basis"])
        else:
            st.info("The twin reported insufficient evidence.")

        for detail in prediction["missing_information"]:
            st.text(detail)
        if prediction["follow_up"]:
            st.text(prediction["follow_up"])
        if prediction["retrieval_note"]:
            st.caption(prediction["retrieval_note"])

    for evidence in prediction["evidence"]:
        with st.expander(f"{evidence['kind'].capitalize()} · {evidence['title']}"):
            st.text(evidence["excerpt"])


def rating(label, options, labels, selected=None):
    return st.selectbox(
        label,
        options,
        index=options.index(selected) if selected in options else None,
        format_func=labels.get,
    )


def review_prediction(base_url: str, trial: dict, path: str):
    prediction = trial["prediction"]
    if prediction["status"] != "prediction":
        st.caption("Insufficient-evidence responses are counted separately in Results.")
        return

    review = trial["review"] or {}
    has_memories = any(item["kind"] == "memory" for item in prediction["evidence"])
    yes_no = {True: "Yes", False: "No"}

    with st.form(f"evaluation_review_{trial['id']}"):
        agreement = rating(
            "How closely did it match your answer?",
            list(AGREEMENT), AGREEMENT, review.get("agreement"),
        )
        relevance = (
            rating(
                "Were the cited memories useful?",
                list(RELEVANCE), RELEVANCE, review.get("memory_relevance"),
            )
            if has_memories else "not_applicable"
        )
        unsupported = rating(
            "Did it make an unsupported claim about you?",
            [True, False], yes_no, review.get("unsupported_claim"),
        )
        needs_correction = rating(
            "Would you correct this prediction?",
            [True, False], yes_no, review.get("needs_correction"),
        )
        notes = st.text_area("What did it get right or miss?", review.get("notes", ""), max_chars=2000)

        if st.form_submit_button("Save review", type="primary"):
            if any(value is None for value in (agreement, relevance, unsupported, needs_correction)):
                st.error("Choose a rating for each question before saving.")
                return

            result = request(base_url, "PUT", f"{path}/review", data={
                "agreement": agreement,
                "memory_relevance": relevance,
                "unsupported_claim": unsupported,
                "needs_correction": needs_correction,
                "notes": notes,
            })
            if result:
                rerun_with_notice("Review saved. Results now include this trial.")


def compare(base_url: str, trials: list[dict]):
    if not trials:
        st.info("Save your own answer to a scenario to start a trial.")
        return

    choices = {item["id"]: item for item in trials}
    keys = list(choices)
    recent = st.session_state.get("evaluation_recent_trial")

    key = st.selectbox(
        "Trial to compare",
        keys,
        index=keys.index(recent) if recent in keys else 0,
        format_func=lambda key: (
            f"{choices[key]['scenario']['id']} · "
            f"{choices[key]['created_at'][:16].replace('T', ' ')}"
        ),
    )

    trial = choices[key]
    path = f"/evaluation/trials/{key}"
    st.text(trial["scenario"]["question"])

    if trial["prediction"] is None:
        st.caption("Your answer is saved. Generate Mirror’s response when you’re ready.")
        provider = request(base_url, "GET", "/mirror/config") or {}
        consent = False

        if provider.get("requires_consent"):
            consent = st.checkbox(
                f"Send the scenario and selected evidence to {provider['provider_host']}",
                key=f"eval_allow_{key}",
            )

        if st.button("Generate prediction", key=f"eval_run_{key}", type="primary"):
            with st.spinner("Generating the evaluation prediction…"):
                result = request(
                    base_url, "POST", f"{path}/predict",
                    data={"send_to_provider": consent},
                )
            if result:
                rerun_with_notice("Prediction saved.")
    else:
        draw_prediction(trial)
        review_prediction(base_url, trial, path)

    with st.expander("Delete trial"):
        confirmed = st.checkbox("Delete this answer and its saved evaluation", key=f"eval_delete_{key}")
        if st.button("Delete evaluation trial", key=f"eval_purge_{key}", disabled=not confirmed):
            if request(base_url, "DELETE", path):
                rerun_with_notice("Evaluation trial deleted.")


def results(base_url: str):
    report = request(base_url, "GET", "/evaluation/summary")
    if report is None:
        return

    columns = st.columns(3)
    columns[0].metric("Trials started", report["trials"])
    columns[1].metric("Predictions reviewed", report["reviewed"])
    columns[2].metric("Insufficient evidence", report["abstentions"])

    st.caption(
        f"{report['awaiting_prediction']} awaiting generation · "
        f"{report['predictions'] - report['reviewed']} predictions awaiting review"
    )

    reviews = report["reviewed"]
    if reviews:
        columns = st.columns(3)
        columns[0].metric("Exact matches", f"{report['match']}/{reviews}")
        columns[1].metric("Partial matches", f"{report['partial']}/{reviews}")
        columns[2].metric("Misses", f"{report['miss']}/{reviews}")

        st.write(f"**Unsupported claims flagged** · {report['unsupported_claims']} of {reviews} reviews")
        st.write(f"**Corrections flagged** · {report['corrections_needed']} of {reviews} reviews")

        st.subheader("Confidence versus agreement")
        st.dataframe([
            {
                "Confidence": row["confidence"].capitalize(),
                "Reviewed": row["reviewed"],
                "Match": row["match"],
                "Partial": row["partial"],
                "Miss": row["miss"],
            }
            for row in report["confidence"]
        ], hide_index=True)

        memory = report["memory_relevance"]
        if memory:
            st.subheader("Cited memory relevance")
            for key, label in RELEVANCE.items():
                st.write(f"{label} · {memory.get(key, 0)}")
    else:
        st.info("Agreement and confidence results appear after you review a prediction.")

    if report["median_latency_ms"] is not None:
        st.caption(f"Median completed-run time · {report['median_latency_ms'] / 1000:.2f} seconds")


def render_evaluation(base_url: str):
    if notice := st.session_state.pop("evaluation_notice", None):
        st.success(notice)

    trials = request(base_url, "GET", "/evaluation/trials")
    if trials is None:
        return

    new_tab, compare_tab, results_tab = st.tabs(
        ["New scenario", "Compare and review", "Results"]
    )
    with new_tab:
        new_trial(base_url)
    with compare_tab:
        compare(base_url, trials)
    with results_tab:
        results(base_url)