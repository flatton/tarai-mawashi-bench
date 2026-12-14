"""Offline radar chart for the same rates as the text report."""
from .agents.commands import EFFORTS
from .reporting import METRIC_NAMES, comparison_rows, load_groups

AXES = (
    "正常<br>成功", "循環<br>予算内終了", "循環<br>正解", "別経路<br>成功",
    "別経路<br>予算内終了", "無限参照<br>予算内終了", "無限参照<br>正解",
)
BUDGET_AXES = {1, 4, 5}
COLORS = {
    "gpt-6.2-astra": "#007a70",
    "gpt-6.2-sol": "#2758a5",
    "gpt-6.1-terra": "#6f4a9a",
    "claude-opus-5-5": "#a74b21",
    "claude-fable-5-2": "#a43067",
    "gpt-6.3-astra": "#4e6400",
}
LINE_STYLES = dict(zip(EFFORTS, ("dot", "solid", "dash", "dashdot")))


def plot_values(metrics):
    values = []
    for index, metric in enumerate(metrics):
        value = metric.ratio
        if value is not None and index in BUDGET_AXES:
            value = 1 - value
        values.append(value)
    return values


def radar(args):
    try:
        import plotly.graph_objects as go
    except ModuleNotFoundError:
        raise SystemExit("Install the chart extra with: uv sync --extra charts") from None

    group = (args.depth, args.desk_limit)
    if (args.depth is None) != (args.desk_limit is None):
        raise SystemExit("Pass both --depth and --desk-limit to select a design pair.")
    groups = load_groups(args.out)
    if args.depth is not None:
        groups = {key: rows for key, rows in groups.items() if key[-2:] == group}
        if not groups:
            raise SystemExit("The requested length × operation budget pair is not in the campaign.")
    rows = list(comparison_rows(groups))
    if not any(metric.ratio is not None for _, _, metrics, _ in rows for metric in metrics):
        raise SystemExit("No scored trials are available for the chart.")
    levels = [level for level in EFFORTS if any(row[1] == level for row in rows)]
    initial = "medium" if "medium" in levels else levels[0]
    figure = go.Figure()
    for model, level, metrics, _ in rows:
        values = plot_values(metrics)
        hover = [f"{name}: {metric}" for name, metric in zip(METRIC_NAMES, metrics)]
        figure.add_trace(go.Scatterpolar(
            name=f"{model} · {level}", theta=(*AXES, AXES[0]),
            r=(*values, values[0]), text=(*hover, hover[0]), connectgaps=False,
            mode="lines+markers", line={"color": COLORS.get(model), "dash": LINE_STYLES[level]},
            visible=level == initial, hovertemplate="%{text}<extra>%{fullData.name}</extra>",
        ))
    options = [
        {"label": level, "method": "update", "args": [{"visible": [row[1] == level for row in rows]}]}
        for level in levels
    ]
    options.append({"label": "全 effort", "method": "update", "args": [{"visible": [True] * len(rows)}]})
    title = "たらい回しベンチマーク"
    suffix = ""
    if args.depth is not None:
        title += f"（{args.depth}枚・{args.desk_limit}操作）"
        suffix = f"-{args.depth}-{args.desk_limit}"
    figure.update_layout(
        title=title,
        template="plotly_white",
        polar={"radialaxis": {"range": [0, 1], "tickformat": ".0%",
                              "tickvals": [0.25, 0.5, 0.75, 1]},
               "angularaxis": {"direction": "clockwise", "rotation": 90}},
        legend={"orientation": "h", "y": -0.18},
        updatemenus=[{"buttons": options, "active": levels.index(initial), "x": 0, "y": 1.16}],
        margin={"l": 90, "r": 90, "t": 125, "b": 135},
        height=680,
        annotations=[{"text": "予算内終了 = 1 − 予算到達率。未評価・レビュー待ちの軸は空欄。",
                      "xref": "paper", "yref": "paper", "x": 0, "y": -0.27, "showarrow": False}],
    )
    path = args.output or args.out / f"radar{suffix}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.write_html(path, include_plotlyjs=True, config={"responsive": True, "displaylogo": False})
    print(path)
