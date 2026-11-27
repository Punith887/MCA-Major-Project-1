"""Lightweight advisory recommendations for predictive alerts."""


def generate_recommendations(alerts: list[dict]) -> list[dict]:
    """Convert predictive utilization alerts into advisory actions."""

    recommendations = []

    for alert in alerts:
        metric = alert["metric"]
        severity = alert["severity"]
        resource = alert["resource"]

        if metric == "cpu":
            if resource == "host":
                actions = [
                    "Inspect CPU-intensive processes using Task Manager.",
                    "Review unnecessary background workloads.",
                    "Review available CPU capacity.",
                ]
            else:
                actions = [
                    "Inspect MiniShop container CPU usage.",
                    "Review request traffic and application bottlenecks.",
                    "Evaluate CPU allocation and scaling options.",
                ]

            title = "Prevent potential CPU saturation"

        elif metric == "memory":
            if resource == "host":
                actions = [
                    "Inspect memory-intensive applications.",
                    "Review unnecessary background applications.",
                    "Evaluate available system memory.",
                ]
            else:
                actions = [
                    "Inspect MiniShop container memory consumption.",
                    "Investigate possible memory leaks.",
                    "Review memory limits and host capacity.",
                ]

            title = "Prevent potential memory saturation"

        else:
            continue

        if severity == "critical":
            priority = "urgent"
            actions.insert(
                0,
                "Review current telemetry promptly before taking action.",
            )
        else:
            priority = "high"

        if alert["forecast_mae"] > 10:
            actions.insert(
                0,
                "Verify forecast reliability and live metrics.",
            )

        recommendations.append({
            "resource": resource,
            "metric": metric,
            "priority": priority,
            "title": title,
            "reason": (
                f"Predicted peak utilization is "
                f"{alert['peak_predicted_value']:.2f}% "
                f"at the +{alert['peak_horizon_minutes']}"
                f"-minute forecast horizon."
            ),
            "actions": actions,
            "requires_approval": True,
            "execution_mode": "advisory",
        })

    return recommendations
