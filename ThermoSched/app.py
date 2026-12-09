import math
from copy import deepcopy

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="ThermoSched | Thermal-Aware CPU Scheduler",
    page_icon="🌡️",
    layout="wide",
)

st.markdown("""
<style>
.block-container {padding-top: 1.5rem; padding-bottom: 2rem;}
.hero {padding: 1.25rem 1.5rem; border-radius: 16px; background: linear-gradient(120deg,#101827,#203b53); color: white; margin-bottom: 1rem;}
.hero h1 {margin: 0; font-size: 2.2rem;}
.hero p {margin: .4rem 0 0 0; color: #d6e4f0;}
.small-note {font-size: .88rem; color: #64748b;}
</style>
<div class="hero">
  <h1>🌡️ ThermoSched</h1>
  <p>Thermal-Aware CPU Scheduling Simulator </p>
</div>
""", unsafe_allow_html=True)

st.write(
    "Simulate task scheduling across multiple CPU cores while estimating core temperature. "
    "Compare a conventional priority-based baseline with the proposed ThermoSched policy."
)

with st.expander("Project scope and assumptions", expanded=False):
    st.markdown("""
**Taken from the submitted project PDF**
- Tasks enter a ready queue.
- Scheduling considers task priority, waiting time, deadlines, and estimated core temperature.
- The simulator evaluates average waiting time, turnaround time, deadline misses, and peak CPU temperature.
- DVFS and task migration are discussed in the report, but are not required in this first prototype.

**Implementation assumptions added for this prototype**
1. This is a software simulation; it does not read or control the laptop's physical CPU temperature.
2. Tasks are non-preemptive: once assigned to a core, a task runs until its burst time is complete.
3. Smaller priority numbers mean higher priority.
4. Temperature follows a simple illustrative model, not a calibrated hardware thermal model.
5. A task's heat contribution is based on its workload intensity; idle cores gradually cool toward ambient temperature.
6. The baseline is non-preemptive priority scheduling. ThermoSched adds waiting-time, deadline-urgency, and thermal-aware core selection.
7. The threshold is a configurable simulation threshold, not a universal CPU safety limit.
""")

def default_tasks():
    return pd.DataFrame([
        {"Task": "T1", "Arrival": 0, "Burst": 5, "Priority": 2, "Deadline": 12, "Intensity": 0.8},
        {"Task": "T2", "Arrival": 0, "Burst": 3, "Priority": 1, "Deadline": 8, "Intensity": 1.0},
        {"Task": "T3", "Arrival": 1, "Burst": 4, "Priority": 3, "Deadline": 15, "Intensity": 0.5},
        {"Task": "T4", "Arrival": 2, "Burst": 2, "Priority": 2, "Deadline": 10, "Intensity": 0.7},
        {"Task": "T5", "Arrival": 4, "Burst": 3, "Priority": 1, "Deadline": 14, "Intensity": 0.9},
    ])

if "task_data" not in st.session_state:
    st.session_state.task_data = default_tasks()

with st.sidebar:
    st.header("Simulation settings")
    core_count = st.slider("Number of CPU cores", min_value=1, max_value=8, value=2)
    initial_temp = st.slider("Initial core temperature (°C)", min_value=25, max_value=95, value=58)
    ambient_temp = st.slider("Ambient temperature (°C)", min_value=15, max_value=40, value=25)
    thermal_threshold = st.slider("Thermal threshold (°C)", min_value=50, max_value=100, value=80)
    heat_rate = st.slider("Heat gain coefficient", min_value=0.2, max_value=5.0, value=2.0, step=0.1)
    cooling_rate = st.slider("Cooling coefficient", min_value=0.01, max_value=0.30, value=0.08, step=0.01)
    st.caption("Heat/cooling coefficients are illustrative model parameters.")
    run_button = st.button("▶ Run simulation", type="primary", use_container_width=True)
    reset_button = st.button("↺ Reset example tasks", use_container_width=True)

if reset_button:
    st.session_state.task_data = default_tasks()

st.subheader("1. Define the workload")
st.caption("Edit the sample tasks or add your own rows. Arrival, burst, priority and deadline are time units; intensity ranges from 0.1 (light) to 1.0 (heavy).")
edited = st.data_editor(
    st.session_state.task_data,
    num_rows="dynamic",
    use_container_width=True,
    hide_index=True,
    column_config={
        "Task": st.column_config.TextColumn("Task ID", required=True),
        "Arrival": st.column_config.NumberColumn("Arrival time", min_value=0, step=1, required=True),
        "Burst": st.column_config.NumberColumn("Burst time", min_value=1, step=1, required=True),
        "Priority": st.column_config.NumberColumn("Priority (1 = highest)", min_value=1, step=1, required=True),
        "Deadline": st.column_config.NumberColumn("Deadline", min_value=1, step=1, required=True),
        "Intensity": st.column_config.NumberColumn("Workload intensity", min_value=0.1, max_value=1.0, step=0.1, required=True),
    },
    key="task_editor",
)
st.session_state.task_data = edited

def validate_tasks(df):
    if df.empty:
        return "Add at least one task."
    if df["Task"].astype(str).str.strip().eq("").any():
        return "Every task must have a Task ID."
    if df["Task"].astype(str).duplicated().any():
        return "Task IDs must be unique."
    numeric_cols = ["Arrival", "Burst", "Priority", "Deadline", "Intensity"]
    for col in numeric_cols:
        if df[col].isna().any():
            return f"Every task needs a value for {col}."
    if (df["Arrival"] < 0).any() or (df["Burst"] < 1).any() or (df["Priority"] < 1).any() or (df["Deadline"] < 1).any():
        return "Arrival must be ≥ 0; burst, priority and deadline must be ≥ 1."
    if ((df["Intensity"] < 0.1) | (df["Intensity"] > 1.0)).any():
        return "Workload intensity must be between 0.1 and 1.0."
    return None

def simulate(df, policy, n_cores, start_temp, ambient, threshold, heat_gain, cool_rate):
    tasks = []
    for _, row in df.iterrows():
        tasks.append({
            "task": str(row["Task"]),
            "arrival": int(row["Arrival"]),
            "burst": int(row["Burst"]),
            "remaining": int(row["Burst"]),
            "priority": int(row["Priority"]),
            "deadline": int(row["Deadline"]),
            "intensity": float(row["Intensity"]),
            "start": None,
            "completion": None,
            "core": None,
            "wait_accum": 0,
        })
    tasks.sort(key=lambda x: (x["arrival"], x["task"]))
    temps = [float(start_temp)] * n_cores
    running = [None] * n_cores
    timeline = []
    temp_history = []
    assignment_log = []
    now = 0
    max_time = sum(t["burst"] for t in tasks) + max(t["arrival"] for t in tasks) + 500
    completed = 0

    while completed < len(tasks) and now < max_time:
        ready = [t for t in tasks if t["arrival"] <= now and t["remaining"] > 0 and t not in running]
        # Dispatch tasks to idle cores, one at a time.
        for core in range(n_cores):
            if running[core] is not None:
                continue
            ready = [t for t in tasks if t["arrival"] <= now and t["remaining"] > 0 and t not in running]
            if not ready:
                continue

            if policy == "baseline":
                # Conventional baseline: priority, then arrival, then task ID.
                chosen = sorted(ready, key=lambda t: (t["priority"], t["arrival"], t["task"]))[0]
                predicted = temps[core] + heat_gain * chosen["intensity"] - cool_rate * (temps[core] - ambient)
            else:
                # Choose task by priority plus waiting-time and deadline urgency.
                def task_score(t):
                    waiting = max(0, now - t["arrival"])
                    slack = t["deadline"] - now - t["remaining"]
                    urgency = 1.0 / max(1, slack + 1) if slack <= 0 else 1.0 / (slack + 1)
                    # Lower score wins: priority remains important, waiting time helps avoid starvation.
                    return (t["priority"] * 3.0 - min(waiting, 20) * 0.15 - urgency * 2.0, t["arrival"], t["task"])
                chosen = sorted(ready, key=task_score)[0]
                # Predict one time unit ahead for every available core, then prefer cooler feasible core.
                core_predictions = [
                    temps[c] + heat_gain * chosen["intensity"] - cool_rate * (temps[c] - ambient)
                    for c in range(n_cores) if running[c] is None
                ]
                feasible = [
                    c for c in range(n_cores)
                    if running[c] is None and
                    temps[c] + heat_gain * chosen["intensity"] - cool_rate * (temps[c] - ambient) <= threshold
                ]
                candidate_cores = feasible if feasible else [c for c in range(n_cores) if running[c] is None]
                core = min(candidate_cores, key=lambda c: (
                    temps[c] + heat_gain * chosen["intensity"] - cool_rate * (temps[c] - ambient), c
                ))
                predicted = temps[core] + heat_gain * chosen["intensity"] - cool_rate * (temps[core] - ambient)

            if chosen["start"] is None:
                chosen["start"] = now
            chosen["core"] = core
            running[core] = chosen
            assignment_log.append({
                "Time": now, "Task": chosen["task"], "Core": f"Core {core + 1}",
                "Current temp (°C)": round(temps[core], 2),
                "Predicted next temp (°C)": round(predicted, 2),
                "Policy": "ThermoSched" if policy == "thermo" else "Priority baseline",
                "Threshold warning": "Yes" if predicted > threshold else "No",
            })

        # Execute one simulation time unit.
        row = {"Time": now}
        for core in range(n_cores):
            task = running[core]
            if task is not None:
                task["remaining"] -= 1
                temps[core] += heat_gain * task["intensity"] - cool_rate * (temps[core] - ambient)
                row[f"Core {core + 1}"] = task["task"]
                if task["remaining"] <= 0:
                    task["completion"] = now + 1
                    completed += 1
                    running[core] = None
            else:
                temps[core] -= cool_rate * (temps[core] - ambient)
                row[f"Core {core + 1}"] = "Idle"
        # Prevent unrealistic runaway in this simple model from destabilizing plotting, not a physical limit.
        temps = [max(ambient, min(150.0, x)) for x in temps]
        timeline.append(row)
        for core in range(n_cores):
            temp_history.append({"Time": now + 1, "Core": f"Core {core + 1}", "Temperature (°C)": round(temps[core], 2)})
        now += 1

    metric_rows = []
    for t in tasks:
        completion = t["completion"] if t["completion"] is not None else now
        turnaround = completion - t["arrival"]
        waiting = turnaround - t["burst"]
        metric_rows.append({
            "Task": t["task"], "Arrival": t["arrival"], "Burst": t["burst"],
            "Priority": t["priority"], "Deadline": t["deadline"],
            "Start": t["start"], "Completion": completion,
            "Turnaround": turnaround, "Waiting": waiting,
            "Deadline status": "Missed" if completion > t["deadline"] else "Met",
            "Core": f"Core {(t['core'] or 0) + 1}" if t["core"] is not None else "Not assigned",
        })
    metrics = pd.DataFrame(metric_rows)
    return {
        "metrics": metrics,
        "timeline": pd.DataFrame(timeline),
        "temperatures": pd.DataFrame(temp_history),
        "assignments": pd.DataFrame(assignment_log),
        "peak_temp": max((x["Temperature (°C)"] for x in temp_history), default=start_temp),
        "deadline_misses": int((metrics["Deadline status"] == "Missed").sum()),
        "avg_wait": float(metrics["Waiting"].mean()),
        "avg_turnaround": float(metrics["Turnaround"].mean()),
        "policy": policy,
    }

err = validate_tasks(edited)
if err:
    st.warning(err)
    st.stop()

if run_button or "simulation_results" not in st.session_state:
    # Save a snapshot so the results correspond to the exact workload/settings used.
    snapshot = edited.copy()
    baseline = simulate(snapshot, "baseline", core_count, initial_temp, ambient_temp, thermal_threshold, heat_rate, cooling_rate)
    thermo = simulate(snapshot, "thermo", core_count, initial_temp, ambient_temp, thermal_threshold, heat_rate, cooling_rate)
    st.session_state.simulation_results = {"baseline": baseline, "thermo": thermo}
    st.session_state.simulation_snapshot = snapshot.copy()

results = st.session_state.simulation_results
baseline = results["baseline"]
thermo = results["thermo"]


# ---------------- CHARTS SECTION ----------------

st.divider()
st.subheader("2. Performance comparison")

comparison = pd.DataFrame([
    {
        "Scheduler": "Priority baseline",
        "Average waiting time": baseline["avg_wait"],
        "Average turnaround time": baseline["avg_turnaround"],
        "Deadline misses": baseline["deadline_misses"],
        "Peak temperature": baseline["peak_temp"],
    },
    {
        "Scheduler": "ThermoSched",
        "Average waiting time": thermo["avg_wait"],
        "Average turnaround time": thermo["avg_turnaround"],
        "Deadline misses": thermo["deadline_misses"],
        "Peak temperature": thermo["peak_temp"],
    },
])

st.dataframe(comparison.round(2), use_container_width=True)

# Chart 1: Performance comparison
try:
    metric_long = comparison.melt(
        id_vars="Scheduler",
        var_name="Metric",
        value_name="Value"
    )

    fig_compare = px.bar(
        metric_long,
        x="Metric",
        y="Value",
        color="Scheduler",
        barmode="group",
        title="Priority Baseline vs ThermoSched",
        text_auto=".2f"
    )

    fig_compare.update_layout(
        height=450,
        xaxis_title="Performance metric",
        yaxis_title="Value",
        xaxis_tickangle=-20,
        legend_title_text="Scheduling algorithm",
        template="plotly_white"
    )

    st.plotly_chart(
        fig_compare,
        use_container_width=True,
        key="performance_comparison_chart"
    )

except Exception as e:
    st.error(f"Performance chart error: {e}")


# Chart 2: CPU temperature over time
st.divider()
st.subheader("3. Thermal behaviour")

try:
    temp_all = pd.concat([
        baseline["temperatures"].assign(
            Scheduler="Priority baseline"
        ),
        thermo["temperatures"].assign(
            Scheduler="ThermoSched"
        )
    ], ignore_index=True)

    if not temp_all.empty:
        fig_temp = px.line(
            temp_all,
            x="Time",
            y="Temperature (°C)",
            color="Core",
            line_dash="Scheduler",
            title="CPU Core Temperature Over Time",
            markers=True,
            facet_col="Scheduler",
            template="plotly_white"
        )

        fig_temp.add_hline(
            y=thermal_threshold,
            line_dash="dash",
            line_color="red",
            annotation_text="Temperature threshold"
        )

        fig_temp.update_layout(
            height=500,
            legend_title_text="CPU core",
            xaxis_title="Simulation time",
            yaxis_title="Temperature (°C)"
        )

        st.plotly_chart(
            fig_temp,
            use_container_width=True,
            key="temperature_chart"
        )
    else:
        st.warning("No temperature data is available. Run the simulation.")

except Exception as e:
    st.error(f"Temperature chart error: {e}")


# Chart 3: CPU execution Gantt chart
st.divider()
st.subheader("4. CPU execution timeline")

try:
    timeline_view = thermo["timeline"].copy()

    if not timeline_view.empty:
        st.dataframe(
            timeline_view,
            use_container_width=True,
            hide_index=True
        )

        gantt_rows = []

        for core_col in [
            c for c in timeline_view.columns
            if c.startswith("Core ")
        ]:
            values = timeline_view[core_col].tolist()

            if not values:
                continue

            start = 0
            current = values[0]

            for i in range(1, len(values) + 1):
                if i == len(values) or values[i] != current:
                    gantt_rows.append({
                        "Core": core_col,
                        "Task": str(current),
                        "Start": start,
                        "Finish": i
                    })

                    if i < len(values):
                        start = i
                        current = values[i]

        gantt = pd.DataFrame(gantt_rows)
        if not gantt.empty:
            # Use numeric bars instead of px.timeline, which can interpret
            # simulation time values as dates and display unwanted years.
            fig_gantt = go.Figure()

            task_colors = {
                "T1": "#8265E8",
                "T2": "#3182F6",
                "T3": "#F04460",
                "T4": "#39C779",
                "T5": "#12B8C9",
                "Idle": "#8265E8",
            }

            for _, row in gantt.iterrows():
                start_time = float(row["Start"])
                finish_time = float(row["Finish"])
                task_name = str(row["Task"])
                core_name = str(row["Core"])

                fig_gantt.add_trace(go.Bar(
                    x=[finish_time - start_time],
                    base=[start_time],
                    y=[core_name],
                    orientation="h",
                    name=task_name,
                    legendgroup=task_name,
                    showlegend=task_name not in gantt.iloc[
                        :gantt.index.get_loc(row.name)
                    ]["Task"].astype(str).tolist(),
                    marker=dict(
                        color=task_colors.get(task_name, "#64748B"),
                        line=dict(color="rgba(255,255,255,0.3)", width=1)
                    ),
                    text=[task_name],
                    textposition="inside",
                    insidetextanchor="middle",
                    hovertemplate=(
                        "Core: %{y}<br>"
                        "Task: " + task_name + "<br>"
                        "Start: " + str(start_time) + "<br>"
                        "Finish: " + str(finish_time) +
                        "<extra></extra>"
                    ),
                ))

            fig_gantt.update_layout(
                title="ThermoSched execution Gantt chart",
                barmode="overlay",
                template="plotly_dark",
                height=350,
                xaxis=dict(
                    title="Time",
                    type="linear",
                    rangemode="tozero",
                    dtick=1,
                    showgrid=True,
                    gridcolor="rgba(255,255,255,0.12)"
                ),
                yaxis=dict(
                    title="",
                    autorange="reversed",
                    categoryorder="array",
                    categoryarray=[
                        f"Core {i}" for i in range(1, core_count + 1)
                    ]
                ),
                legend_title_text="Task",
                margin=dict(l=30, r=30, t=60, b=50)
            )

            st.plotly_chart(
                fig_gantt,
                use_container_width=True,
                key="thermosched_gantt_chart"
            )

        else:
                st.warning("No execution timeline is available.")
    else:
        st.warning("Run the simulation to generate the timeline.")

except Exception as e:
    st.error(f"Gantt chart error: {e}")

st.subheader("5. Task-level results")
tab1, tab2, tab3 = st.tabs(["ThermoSched tasks", "Dispatch decisions", "Baseline tasks"])
with tab1:
    st.dataframe(thermo["metrics"], use_container_width=True, hide_index=True)
with tab2:
    if not thermo["assignments"].empty:
        st.dataframe(thermo["assignments"], use_container_width=True, hide_index=True)
    else:
        st.info("No dispatch decisions were recorded.")
with tab3:
    st.dataframe(baseline["metrics"], use_container_width=True, hide_index=True)

csv1, csv2 = st.columns(2)
with csv1:
    st.download_button("Download ThermoSched task results (CSV)", thermo["metrics"].to_csv(index=False),
                       file_name="thermosched_task_results.csv", mime="text/csv", use_container_width=True)
with csv2:
    st.download_button("Download temperature history (CSV)", thermo["temperatures"].to_csv(index=False),
                       file_name="thermosched_temperature_history.csv", mime="text/csv", use_container_width=True)

st.divider()
st.subheader("6. How to interpret the result")
st.markdown("""
- **Average waiting time** = average of (completion time − arrival time − burst time).
- **Turnaround time** = completion time − arrival time.
- **Deadline miss** = task completion time is later than its deadline.
- **Peak simulated temperature** = highest temperature recorded by the simplified thermal model.
- **Thermal threshold warning** = the one-time-unit predicted temperature is above the configured threshold at dispatch.
""")
st.info("For a fair comparison, keep the same tasks, core count, initial temperatures, ambient temperature, and thermal coefficients for both schedulers. The simulator models scheduling behaviour; it does not control the real CPU.")
