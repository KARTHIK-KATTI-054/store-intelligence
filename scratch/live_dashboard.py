import time
import os
import sys
import requests
from datetime import datetime

try:
    from rich.console import Console
    from rich.layout import Layout
    from rich.panel import Panel
    from rich.table import Table
    from rich.live import Live
    from rich import box
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

API_BASE = "http://localhost:8000"
STORE_ID = "STORE_BLR_002"

def fetch_metrics():
    try:
        r = requests.get(f"{API_BASE}/stores/{STORE_ID}/metrics", timeout=1.0)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None

def fetch_anomalies():
    try:
        r = requests.get(f"{API_BASE}/stores/{STORE_ID}/anomalies", timeout=1.0)
        if r.status_code == 200:
            return r.json().get("anomalies", [])
    except Exception:
        pass
    return []

def generate_layout(metrics, anomalies) -> Layout:
    layout = Layout()
    
    # Split into header, body, and footer
    layout.split(
        Layout(name="header", size=3),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=3)
    )
    
    # Header Panel
    time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    layout["header"].update(
        Panel(
            f"[bold purple]APEX RETAIL[/bold purple] | Real-Time Store Intelligence Dashboard | Store: [cyan]{STORE_ID}[/cyan] | Time: {time_str}",
            border_style="purple"
        )
    )
    
    # Body split into left (metrics table) and right (alerts/anomalies)
    layout["body"].split_row(
        Layout(name="metrics", ratio=2),
        Layout(name="alerts", ratio=1)
    )
    
    # Left Body Panel: Metrics
    if metrics:
        metrics_table = Table(box=box.SIMPLE, expand=True)
        metrics_table.add_column("Metric Description", style="cyan")
        metrics_table.add_column("Value", style="green", justify="right")
        
        metrics_table.add_row("Unique Visitors Today", str(metrics.get("unique_visitors", 0)))
        metrics_table.add_row("POS Conversion Rate", f"{round(metrics.get('conversion_rate', 0.0) * 100, 2)}%")
        metrics_table.add_row("Current Billing Queue Depth", str(metrics.get("current_queue_depth", 0)))
        metrics_table.add_row("Queue Abandonment Rate", f"{round(metrics.get('abandonment_rate', 0.0) * 100, 2)}%")
        
        dwells = metrics.get("avg_dwell_per_zone", [])
        if dwells:
            metrics_table.add_row("[bold]Average Zone Dwell Times[/bold]", "")
            for dw in dwells:
                zone = dw.get("zone_id")
                avg_ms = dw.get("avg_dwell_ms", 0.0)
                metrics_table.add_row(f"  • {zone}", f"{round(avg_ms / 1000.0, 1)} seconds")
                
        layout["metrics"].update(
            Panel(metrics_table, title="[bold green]Live Analytical Metrics[/bold green]", border_style="green")
        )
    else:
        layout["metrics"].update(
            Panel("\n[red]Unable to connect to Ingestion API server at http://localhost:8000.[/red]\n[yellow]Please ensure FastAPI is active (run 'docker compose up' or uvicorn).[/yellow]", title="[bold red]System Connection Lost[/bold red]", border_style="red")
        )
        
    # Right Body Panel: Alerts / Anomalies
    alert_table = Table(box=box.SIMPLE, expand=True)
    alert_table.add_column("Type", style="yellow")
    alert_table.add_column("Severity", style="bold red")
    alert_table.add_column("Suggested Action", style="magenta")
    
    if anomalies:
        for an in anomalies:
            sev = an.get("severity", "INFO")
            sev_color = "red" if sev == "CRITICAL" else "yellow" if sev == "WARN" else "cyan"
            alert_table.add_row(
                an.get("anomaly_type"),
                f"[{sev_color}]{sev}[/{sev_color}]",
                an.get("suggested_action")
            )
        layout["alerts"].update(
            Panel(alert_table, title="[bold red]Active Operational Anomalies[/bold red]", border_style="red")
        )
    else:
        layout["alerts"].update(
            Panel("\n[green]No active system anomalies detected. All operations stable.[/green]", title="[bold green]System Status[/bold green]", border_style="green")
        )
        
    # Footer Panel
    layout["footer"].update(
        Panel("Status: [bold green]Online[/bold green] | Simulated Real-Time Camera feed active | Press Ctrl+C to Exit", border_style="purple")
    )
    
    return layout

def main():
    if not HAS_RICH:
        print("Please install 'rich' to view the live high-fidelity terminal dashboard:")
        print("pip install rich")
        sys.exit(1)
        
    console = Console()
    console.print("[purple]Spinning up Real-Time Store Intelligence Dashboard...[/purple]")
    time.sleep(1.0)
    
    try:
        with Live(generate_layout(None, []), refresh_per_second=1, screen=True) as live:
            while True:
                metrics = fetch_metrics()
                anomalies = fetch_anomalies()
                live.update(generate_layout(metrics, anomalies))
                time.sleep(1.0)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
