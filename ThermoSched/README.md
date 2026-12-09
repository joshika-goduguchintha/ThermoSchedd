# ThermoSched — Thermal-Aware CPU Scheduling Simulator

A Python + Streamlit prototype based on the submitted Operating Systems project report.

## Features
- Editable workload/task table
- Multi-core CPU simulation
- Priority-based baseline scheduler
- ThermoSched policy that considers priority, waiting time, deadline urgency, and predicted core temperature
- Simple simulated thermal model with heating and cooling
- Waiting time, turnaround time, deadline misses, peak temperature
- Temperature plots, execution timeline, Gantt chart, CSV exports

## Requirements
- Python 3.10 or newer recommended
- pip

## Run locally

Open a terminal in this folder and run:

```bash
pip install -r requirements.txt
streamlit run app.py
```

Streamlit will print a local URL, usually `http://localhost:8501`.

## Project-specific assumptions (not specified fully in the report)
1. This is a simulation, not physical CPU temperature monitoring or control.
2. Tasks are non-preemptive and run to completion once assigned to a core.
3. Smaller priority number means higher priority.
4. The baseline is non-preemptive priority scheduling.
5. ThermoSched combines priority, waiting time, deadline urgency, and core-temperature-aware assignment.
6. Temperature uses an illustrative discrete-time model:
   `T_next = T_current + heat_gain * intensity - cooling_rate * (T_current - ambient)`
7. Temperature parameters are adjustable and are not calibrated to a specific processor.
8. If all cores are predicted to exceed the threshold, the scheduler assigns to the coolest available core rather than deadlocking.

## Suggested demonstration
1. Run the default tasks and note all four main metrics.
2. Increase one task's workload intensity and run again.
3. Increase the initial temperature or lower the thermal threshold.
4. Compare the Priority baseline with ThermoSched.
5. Explain the trade-off: temperature-aware assignment may improve simulated thermal behaviour, but it is not guaranteed to improve every scheduling metric.

## Important limitation
The report mentions DVFS and task migration as thermal-management techniques. This initial implementation does not dynamically change a real processor frequency or migrate a running task; those can be extensions after validating this baseline simulator.
