import warnings
warnings.filterwarnings("ignore", category=UserWarning, message=".*flaml.automl.*")

import os
import sys
import asyncio
from typing import Any

# Prevent UnicodeEncodeError on Windows command prompt when printing unicode symbols
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if sys.stderr.encoding != 'utf-8':
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

import typer
from rich.console import Console
from rich.prompt import Prompt
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.live import Live

# Ensure workspace folders can be imported
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.tools import set_workspace_root, execute_command
set_workspace_root(os.getcwd())

from backend.orchestrator import OrchestrationEngine
from backend.indexer import CodeIndexer
from backend.db import init_db

app = typer.Typer(help="Production-Grade Local AI Coding Assistant CLI")
console = Console()

def run_local_task(prompt: str):
    """Run orchestration engine in a sync wrapper and render live outputs."""
    init_db()
    
    # Simple event-handler mapping to Rich console
    def broadcast_callback(event_type: str, data: Any):
        if event_type == "agent_message":
            sender = data.get("sender", "Agent")
            recipient = data.get("recipient", "All")
            content = data.get("content", "")
            
            # Format header
            header = f"\n[bold cyan]● {sender}[/bold cyan] -> [bold magenta]{recipient}[/bold magenta]"
            console.print(header)
            
            # Print markdown content
            console.print(Panel(content.strip(), border_style="dim"))
            
        elif event_type == "tool_call":
            name = data.get("name")
            args = data.get("arguments", {})
            console.print(f"  [yellow]⚙ Executing tool:[/yellow] [bold green]{name}[/bold green] with args: {json.dumps(args.get('kwargs', {}))}")
            
        elif event_type == "tool_response":
            name = data.get("name")
            result = data.get("result", "")
            # Truncate result for CLI display
            trunc = result[:300] + "..." if len(result) > 300 else result
            console.print(f"  [green]✓ Tool {name} responded:[/green]\n  [dim]{trunc}[/dim]")

    import json
    
    engine = OrchestrationEngine(session_id="cli-session", broadcast_callback=broadcast_callback)
    
    console.print(Panel(f"Starting Multi-Agent Coding Crew for Task:\n[bold white]{prompt}[/bold white]", title="Local AI Assistant", border_style="cyan"))
    
    # AutoGen requires an async loop
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(engine.start_task(prompt))
    finally:
        loop.close()

@app.command("task")
def run_task(prompt: str = typer.Argument(..., help="The instruction for the AI crew")):
    """Run a single coding task to completion in the terminal."""
    run_local_task(prompt)

@app.command("search")
def run_search(query: str = typer.Argument(..., help="Query to search the codebase semantically")):
    """Search code files semantically using FAISS and local embeddings."""
    init_db()
    indexer = CodeIndexer()
    indexer.index_workspace()
    
    results = indexer.search(query, top_k=5)
    if not results:
        console.print("[yellow]No relevant code snippets found.[/yellow]")
        return
        
    table = Table(title=f"Semantic Search Results for: {query}")
    table.add_column("File", style="cyan")
    table.add_column("Lines", style="green")
    table.add_column("Score", style="yellow")
    table.add_column("Preview", style="white")
    
    for r in results:
        preview = r["content"].strip().split("\n")[:3]
        preview_str = "\n".join(preview) + "\n..." if len(r["content"].strip().split("\n")) > 3 else "\n".join(preview)
        table.add_row(
            r["path"],
            f"{r['start_line']}-{r['end_line']}",
            f"{r['score']:.4f}",
            preview_str
        )
        
    console.print(table)

@app.command("interactive")
def interactive_mode():
    """Start an interactive command session (interactive mode)."""
    init_db()
    console.print(Panel("Entering Interactive Mode. Type [bold cyan]/help[/bold cyan] for slash commands, or type your request.", subtitle="ctrl+c to exit", border_style="blue"))
    
    while True:
        try:
            inp = Prompt.ask("\n[bold green]Assistant[/bold green] >")
            if not inp.strip():
                continue
                
            # Slash commands
            if inp.startswith("/"):
                cmd_parts = inp.strip().split(" ", 1)
                cmd = cmd_parts[0].lower()
                arg = cmd_parts[1] if len(cmd_parts) > 1 else ""
                
                if cmd == "/exit" or cmd == "/quit":
                    console.print("[yellow]Exiting interactive session. Goodbye![/yellow]")
                    break
                elif cmd == "/help":
                    console.print("[bold cyan]Slash Commands:[/bold cyan]")
                    console.print("  [bold]/plan[/bold] <task>       - Ask Planner to generate a roadmap")
                    console.print("  [bold]/search[/bold] <query>    - Perform FAISS semantic code search")
                    console.print("  [bold]/git[/bold] <args>        - Execute a git command in workspace")
                    console.print("  [bold]/review[/bold] <file>     - Request Reviewer to audit a file")
                    console.print("  [bold]/exit[/bold]             - Quit interactive mode")
                elif cmd == "/plan" and arg:
                    prompt = f"Planner, generate a detailed implementation plan for this goal: {arg}"
                    run_local_task(prompt)
                elif cmd == "/search" and arg:
                    run_search(arg)
                elif cmd == "/git":
                    res = execute_command(f"git {arg}" if arg else "git status")
                    console.print(Panel(res, title="Git Output", border_style="magenta"))
                elif cmd == "/review" and arg:
                    prompt = f"Reviewer, audit the contents of this file: {arg}. Highlight design flaws and bugs."
                    run_local_task(prompt)
                else:
                    console.print(f"[red]Unknown slash command or missing arguments: {cmd}[/red]")
            else:
                run_local_task(inp)
                
        except KeyboardInterrupt:
            console.print("\n[yellow]Interrupted by user. Type /exit to quit.[/yellow]")
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")

if __name__ == "__main__":
    app()
