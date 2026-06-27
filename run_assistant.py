import warnings
warnings.filterwarnings("ignore", category=UserWarning, message=".*flaml.automl.*")

import sys
import os
import uvicorn

# Ensure current directory is in search path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

def print_usage():
    print("\n=======================================================")
    print("   LOCAL-FIRST AI CODING ASSISTANT RUNNER (AUTOGEN)   ")
    print("=======================================================")
    print("Usage:")
    print("  python run_assistant.py server      - Starts FastAPI Backend Server (port 8000)")
    print("  python run_assistant.py cli         - Starts Typer Interactive Terminal REPL")
    print("  python run_assistant.py task <task> - Executes a single crew task in terminal")
    print("=======================================================\n")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print_usage()
        sys.exit(0)

    command = sys.argv[1].lower()

    if command == "server":
        print("Initializing database and starting FastAPI Backend Server...")
        print("Web UI will be accessible at: http://localhost:8000")
        uvicorn.run("backend.app:app", host="0.0.0.0", port=8000, reload=False)
    elif command == "cli":
        from cli.main import interactive_mode
        interactive_mode()
    elif command == "task":
        if len(sys.argv) < 3:
            print("Error: Prompt is required for 'task' mode.")
            print("Example: python run_assistant.py task 'write a python script calculating Fibonacci numbers'")
            sys.exit(1)
        prompt = sys.argv[2]
        from cli.main import run_local_task
        run_local_task(prompt)
    else:
        print(f"Unknown command: {command}")
        print_usage()
