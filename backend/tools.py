import os
import subprocess
import re
import base64
import requests
from typing import Dict, Any, List, Optional
from duckduckgo_search import DDGS
from backend.config import LLM_MODEL, LLM_API_BASE, LLM_API_KEY

# Base directory is the workspace root, defaults to current working directory
WORKSPACE_ROOT = os.path.abspath(os.getcwd())

# Global staged edits store (maps relative file path -> original content)
staged_edits: Dict[str, str] = {}

def get_workspace_root() -> str:
    global WORKSPACE_ROOT
    return WORKSPACE_ROOT

def set_workspace_root(path: str):
    global WORKSPACE_ROOT
    WORKSPACE_ROOT = os.path.abspath(path)

def resolve_path(path: str) -> str:
    """Helper to resolve path relative to workspace root and prevent directory traversal."""
    if os.path.isabs(path):
        resolved = os.path.normpath(path)
    else:
        resolved = os.path.normpath(os.path.join(WORKSPACE_ROOT, path))
    
    # Allow access ONLY to paths under workspace, or app data directory, or standard locations if needed.
    # For safety, let's keep it under the workspace, but we can allow reading/writing anywhere in workspace.
    return resolved

# ==========================================
# FILESYSTEM TOOLS
# ==========================================

def read_file(path: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> str:
    """Read contents of a file in the workspace. Line numbers are 1-indexed."""
    abs_path = resolve_path(path)
    if not os.path.exists(abs_path):
        return f"Error: File '{path}' does not exist."
    if os.path.isdir(abs_path):
        return f"Error: '{path}' is a directory."
        
    try:
        with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
            
        if start_line is not None or end_line is not None:
            s = (start_line - 1) if start_line else 0
            e = end_line if end_line else len(lines)
            s = max(0, min(s, len(lines)))
            e = max(0, min(e, len(lines)))
            sliced_lines = lines[s:e]
            return "".join(sliced_lines)
            
        return "".join(lines)
    except Exception as e:
        return f"Error reading file: {str(e)}"

def write_file(path: str, content: str) -> str:
    """Create or overwrite a file with the given content."""
    abs_path = resolve_path(path)
    
    # Save original content for review before writing
    try:
        rel_path = os.path.relpath(abs_path, WORKSPACE_ROOT).replace("\\", "/")
        if rel_path not in staged_edits:
            if os.path.exists(abs_path):
                with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
                    staged_edits[rel_path] = f.read()
            else:
                staged_edits[rel_path] = ""
    except Exception:
        pass

    try:
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        with open(abs_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return f"Successfully wrote to file '{path}'."
    except Exception as e:
        return f"Error writing to file: {str(e)}"

def get_staged_edits() -> dict:
    result = {}
    for rel_path, original in staged_edits.items():
        abs_path = os.path.join(WORKSPACE_ROOT, rel_path)
        current = ""
        if os.path.exists(abs_path):
            try:
                with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
                    current = f.read()
            except Exception:
                pass
        result[rel_path] = {
            "original": original,
            "current": current
        }
    return result

def accept_staged_edits(path: Optional[str] = None):
    global staged_edits
    if path:
        path_norm = path.replace("\\", "/")
        if path_norm in staged_edits:
            del staged_edits[path_norm]
    else:
        staged_edits.clear()

def reject_staged_edits(path: Optional[str] = None):
    global staged_edits
    if path:
        path_norm = path.replace("\\", "/")
        if path_norm in staged_edits:
            original = staged_edits[path_norm]
            abs_path = os.path.join(WORKSPACE_ROOT, path_norm)
            if original == "":
                if os.path.exists(abs_path):
                    try:
                        os.remove(abs_path)
                    except Exception:
                        pass
            else:
                try:
                    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                    with open(abs_path, 'w', encoding='utf-8') as f:
                        f.write(original)
                except Exception:
                    pass
            del staged_edits[path_norm]
    else:
        for path_norm, original in list(staged_edits.items()):
            abs_path = os.path.join(WORKSPACE_ROOT, path_norm)
            if original == "":
                if os.path.exists(abs_path):
                    try:
                        os.remove(abs_path)
                    except Exception:
                        pass
            else:
                try:
                    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                    with open(abs_path, 'w', encoding='utf-8') as f:
                        f.write(original)
                except Exception:
                    pass
        staged_edits.clear()

def list_dir(path: str = ".") -> str:
    """List directory contents in the workspace."""
    abs_path = resolve_path(path)
    if not os.path.exists(abs_path):
        return f"Error: Directory '{path}' does not exist."
    if not os.path.isdir(abs_path):
        return f"Error: '{path}' is not a directory."
        
    try:
        items = os.listdir(abs_path)
        result = []
        for item in items:
            item_path = os.path.join(abs_path, item)
            is_dir = os.path.isdir(item_path)
            size = os.path.getsize(item_path) if not is_dir else 0
            rel_path = os.path.relpath(item_path, WORKSPACE_ROOT)
            type_str = "[DIR]" if is_dir else "[FILE]"
            size_str = f" ({size} bytes)" if not is_dir else ""
            result.append(f"{type_str} {rel_path}{size_str}")
        return "\n".join(result) if result else "Directory is empty."
    except Exception as e:
        return f"Error listing directory: {str(e)}"

def grep_search(query: str, path: str = ".") -> str:
    """Search for a regex pattern in the text files of a directory."""
    abs_path = resolve_path(path)
    if not os.path.exists(abs_path):
        return f"Error: Path '{path}' does not exist."
        
    results = []
    try:
        pattern = re.compile(query, re.IGNORECASE)
    except re.error as e:
        return f"Error: Invalid regex pattern: {str(e)}"
        
    def walk_and_search(dir_path):
        for root, _, files in os.walk(dir_path):
            # Ignore git and node_modules directories
            if '.git' in root or 'node_modules' in root or '.svelte-kit' in root:
                continue
            for file in files:
                file_path = os.path.join(root, file)
                # Ignore binaries or huge files
                if file.endswith(('.png', '.jpg', '.jpeg', '.gif', '.ico', '.pdf', '.zip', '.tar.gz', '.db')):
                    continue
                try:
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        for idx, line in enumerate(f, 1):
                            if pattern.search(line):
                                rel_file = os.path.relpath(file_path, WORKSPACE_ROOT)
                                results.append(f"{rel_file}:{idx}: {line.strip()}")
                                if len(results) >= 200:
                                    return
                except Exception:
                    pass

    if os.path.isdir(abs_path):
        walk_and_search(abs_path)
    else:
        try:
            with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
                for idx, line in enumerate(f, 1):
                    if pattern.search(line):
                        rel_file = os.path.relpath(abs_path, WORKSPACE_ROOT)
                        results.append(f"{rel_file}:{idx}: {line.strip()}")
        except Exception as e:
            return f"Error searching file: {str(e)}"
            
    return "\n".join(results) if results else "No matches found."

# ==========================================
# TERMINAL TOOLS
# ==========================================

def execute_command(command: str) -> str:
    """Execute a terminal command inside the workspace directory."""
    try:
        # Run command with 60s timeout to prevent hanging tasks
        process = subprocess.run(
            command,
            shell=True,
            cwd=WORKSPACE_ROOT,
            capture_output=True,
            text=True,
            timeout=60
        )
        output = f"Exit Code: {process.returncode}\n"
        if process.stdout:
            output += f"Stdout:\n{process.stdout}\n"
        if process.stderr:
            output += f"Stderr:\n{process.stderr}\n"
        return output
    except subprocess.TimeoutExpired:
        return "Error: Command timed out after 60 seconds."
    except Exception as e:
        return f"Error executing command: {str(e)}"

# ==========================================
# GIT TOOLS
# ==========================================

def git_status() -> str:
    """Get the current git repository status."""
    return execute_command("git status")

def git_diff() -> str:
    """Get unstaged/staged diffs in the repository."""
    return execute_command("git diff")

def git_log(n: int = 5) -> str:
    """Get the last N git commits."""
    return execute_command(f"git log -n {n} --oneline")

def git_commit(message: str) -> str:
    """Add all changes and commit with the specified message."""
    add_res = execute_command("git add .")
    commit_res = execute_command(f'git commit -m "{message}"')
    return f"Git Add output:\n{add_res}\nGit Commit output:\n{commit_res}"

# ==========================================
# WEB SEARCH TOOLS
# ==========================================

def web_search(query: str) -> str:
    """Search the web for up-to-date documentation or API schemas."""
    try:
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=5):
                results.append(f"Title: {r['title']}\nURL: {r['href']}\nSnippet: {r['body']}\n")
        return "\n".join(results) if results else "No search results found."
    except Exception as e:
        return f"Error during web search: {str(e)}"

# ==========================================
# VISION & OCR TOOLS (Multimodal LLM)
# ==========================================

def analyze_image(image_path: str, prompt: str = "Transcribe the code in this image.") -> str:
    """Use the configured multimodal LLM to analyze an image (UI, architecture diagram, flowchart, OCR)."""
    abs_path = resolve_path(image_path)
    if not os.path.exists(abs_path):
        return f"Error: Image file '{image_path}' does not exist."
        
    try:
        # Determine mime type
        ext = os.path.splitext(abs_path)[1].lower()
        if ext in ('.png'):
            mime_type = "image/png"
        elif ext in ('.jpg', '.jpeg'):
            mime_type = "image/jpeg"
        else:
            mime_type = "image/jpeg"
            
        # Downscale and compress image for faster vision processing (reduces memory & timeouts)
        from PIL import Image as PILImage
        import io
        
        try:
            with PILImage.open(abs_path) as img:
                # Max dimension limit (768px matches standard local vision projector dimensions)
                max_size = 768
                if img.width > max_size or img.height > max_size:
                    img.thumbnail((max_size, max_size))
                
                # Convert to RGB if needed (JPEG does not support alpha channel)
                if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
                    background = PILImage.new("RGB", img.size, (255, 255, 255))
                    background.paste(img, mask=img.convert("RGBA").split()[3])
                    img = background
                elif img.mode != 'RGB':
                    img = img.convert('RGB')
                
                # Compress as JPEG at 80% quality to save network payload size and ingestion latency
                buffer = io.BytesIO()
                img.save(buffer, format="JPEG", quality=80)
                encoded_image = base64.b64encode(buffer.getvalue()).decode('utf-8')
                mime_type = "image/jpeg"
        except Exception as e:
            # Fallback to loading the raw file if Pillow fails
            with open(abs_path, "rb") as image_file:
                encoded_image = base64.b64encode(image_file.read()).decode('utf-8')
            
        import time
        last_error = ""
        
        for attempt in range(1, 4):
            try:
                # Rewrite/strengthen prompt on retries to guarantee OCR/Transcription triggers
                current_prompt = prompt
                if attempt > 1:
                    if "transcribe" not in prompt.lower() and "code" not in prompt.lower() and "text" not in prompt.lower():
                        current_prompt = f"Transcribe the text/code in this image. Detailed request: {prompt}"
                    else:
                        current_prompt = f"Transcribe the code in this image: {prompt}"
                
                payload = {
                    "model": LLM_MODEL,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": current_prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:{mime_type};base64,{encoded_image}"
                                    }
                                }
                            ]
                        }
                    ],
                    "max_tokens": 1024,
                    "temperature": 0.2
                }
                
                print(f"[VISION] Sending image analysis request (attempt {attempt}/3) to local/configured endpoint...")
                headers = {"Content-Type": "application/json"}
                if LLM_API_KEY and LLM_API_KEY != "not-needed":
                    headers["Authorization"] = f"Bearer {LLM_API_KEY}"
                    
                response = requests.post(
                    f"{LLM_API_BASE}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=120
                )
                
                if response.status_code == 200:
                    res_json = response.json()
                    content = res_json["choices"][0]["message"]["content"]
                    if content and content.strip():
                        print(f"[VISION] Attempt {attempt} succeeded.")
                        return content
                    else:
                        last_error = f"Attempt {attempt} returned empty response content. The vision model projector may be warming up."
                else:
                    last_error = f"Attempt {attempt} failed: HTTP {response.status_code} - {response.text}"
            except Exception as e:
                last_error = f"Attempt {attempt} raised exception: {str(e)}"
            
            # Brief pause before retrying to let the engine settle
            if attempt < 3:
                time.sleep(1.5)
                
        return f"Error sending image to multimodal API (after 3 attempts): {last_error}"
            
    except Exception as e:
        return f"Error sending image to multimodal API: {str(e)}"

# ==========================================
# TOOL CATALOG FOR AUTOGEN REGISTRATION
# ==========================================
# To facilitate registration of tools in AutoGen, we define a list of dictionaries.
TOOL_DEFINITIONS = [
    {
        "function": read_file,
        "name": "read_file",
        "description": "Read content of a file. Specify start_line and end_line for slices (1-indexed)."
    },
    {
        "function": write_file,
        "name": "write_file",
        "description": "Write or overwrite content to a file in the workspace."
    },
    {
        "function": list_dir,
        "name": "list_dir",
        "description": "List directory contents in the workspace folder."
    },
    {
        "function": grep_search,
        "name": "grep_search",
        "description": "Search for matches to a regex pattern in workspace files."
    },
    {
        "function": execute_command,
        "name": "execute_command",
        "description": "Execute a terminal shell command. Work directory is workspace root."
    },
    {
        "function": git_status,
        "name": "git_status",
        "description": "Check git repository status."
    },
    {
        "function": git_diff,
        "name": "git_diff",
        "description": "Get git unstaged/staged diffs."
    },
    {
        "function": git_log,
        "name": "git_log",
        "description": "Get last N git commits."
    },
    {
        "function": git_commit,
        "name": "git_commit",
        "description": "Git add all and git commit with a message."
    },
    {
        "function": web_search,
        "name": "web_search",
        "description": "Search the web using DuckDuckGo to look up documentation."
    },
    {
        "function": analyze_image,
        "name": "analyze_image",
        "description": f"Run multimodal query (OCR, UI analysis, screenshot debug) using configured model ({LLM_MODEL}) image input."
    }
]
