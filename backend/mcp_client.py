import os
import json
import subprocess
import threading
import queue
from typing import Dict, Any, List, Optional

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG_PATH = os.path.join(WORKSPACE_ROOT, "mcp_config.json")

class MCPServerConnection:
    """Manages connection to a single stdio-based MCP Server."""
    def __init__(self, name: str, command: str, args: List[str], env: Optional[Dict[str, str]] = None):
        self.name = name
        self.command = command
        self.args = args
        self.env = {**os.environ, **(env or {})}
        self.process: Optional[subprocess.Popen] = None
        self.request_id = 0
        self.response_queues: Dict[int, queue.Queue] = {}
        self.lock = threading.Lock()
        self.reader_thread: Optional[threading.Thread] = None
        self.running = False

    def start(self) -> bool:
        try:
            # On Windows, subprocess requires command.cmd for script wrappers like npx or npm
            cmd = self.command
            if os.name == 'nt' and cmd in ('npx', 'npm', 'node'):
                if cmd in ('npx', 'npm'):
                    cmd = f"{cmd}.cmd"
            
            self.process = subprocess.Popen(
                [cmd] + self.args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=0,
                env=self.env
            )
            self.running = True
            self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
            self.reader_thread.start()
            
            # Allow subprocess time to start up before sending the initialization request
            import time
            time.sleep(2.0)
            
            # Send MCP protocol initialization handshake
            init_params = {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "LocalAssistantClient",
                    "version": "1.0.0"
                }
            }
            init_res = self.send_request("initialize", init_params, timeout=5.0)
            if init_res:
                self.send_notification("notifications/initialized", {})
            else:
                print(f"Warning: MCP Server '{self.name}' did not respond to initialize handshake.")
                
            return True
        except Exception as e:
            print(f"Failed to start MCP server '{self.name}': {e}")
            return False

    def _read_loop(self):
        while self.running and self.process and self.process.stdout:
            line = self.process.stdout.readline()
            if not line:
                break
            try:
                msg = json.loads(line.strip())
                if "id" in msg:
                    msg_id = msg["id"]
                    with self.lock:
                        if msg_id in self.response_queues:
                            self.response_queues[msg_id].put(msg)
            except Exception as e:
                # Log parse error or skip non-json lines
                pass

    def send_request(self, method: str, params: Dict[str, Any], timeout: float = 10.0) -> Optional[Dict[str, Any]]:
        if not self.running or not self.process or not self.process.stdin:
            return None

        with self.lock:
            self.request_id += 1
            curr_id = self.request_id
            q = queue.Queue()
            self.response_queues[curr_id] = q

        request = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
            "id": curr_id
        }

        try:
            self.process.stdin.write(json.dumps(request) + "\n")
            self.process.stdin.flush()
        except Exception as e:
            print(f"Error writing to MCP server '{self.name}': {e}")
            return None

        try:
            response = q.get(timeout=timeout)
            with self.lock:
                del self.response_queues[curr_id]
            return response
        except queue.Empty:
            with self.lock:
                if curr_id in self.response_queues:
                    del self.response_queues[curr_id]
            print(f"MCP server '{self.name}' request {curr_id} timed out.")
            return None

    def send_notification(self, method: str, params: Dict[str, Any]):
        if not self.running or not self.process or not self.process.stdin:
            return
        notification = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params
        }
        try:
            self.process.stdin.write(json.dumps(notification) + "\n")
            self.process.stdin.flush()
        except Exception as e:
            print(f"Error writing notification to MCP server '{self.name}': {e}")

    def list_tools(self) -> List[Dict[str, Any]]:
        """List tools available on this server."""
        res = self.send_request("tools/list", {})
        if res and "result" in res and "tools" in res["result"]:
            return res["result"]["tools"]
        return []

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        """Call a tool on this server and return string response."""
        res = self.send_request("tools/call", {"name": name, "arguments": arguments}, timeout=30.0)
        if res and "result" in res:
            result = res["result"]
            if "content" in result:
                contents = []
                for item in result["content"]:
                    if item.get("type") == "text":
                        contents.append(item.get("text", ""))
                return "\n".join(contents)
            return json.dumps(result)
        if res and "error" in res:
            return f"Error executing tool '{name}': {json.dumps(res['error'])}"
        return f"Error executing tool '{name}': No response from server."

    def stop(self):
        self.running = False
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self.process.kill()

class MCPManager:
    """Loads configuration and coordinates multiple MCP Server connections."""
    def __init__(self, config_path: str = DEFAULT_CONFIG_PATH):
        self.config_path = config_path
        self.servers: Dict[str, MCPServerConnection] = {}
        self.load_and_start()

    def load_and_start(self):
        if not os.path.exists(self.config_path):
            # Create a default dummy config file if not exists
            default_config = {
                "mcpServers": {
                    # Example layout:
                    # "weather": {
                    #     "command": "npx",
                    #     "args": ["-y", "@modelcontextprotocol/server-everything"]
                    # }
                }
            }
            try:
                with open(self.config_path, 'w', encoding='utf-8') as f:
                    json.dump(default_config, f, indent=2)
            except Exception:
                pass
            return

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            servers_config = config.get("mcpServers", {})
            for name, sc in servers_config.items():
                cmd = sc.get("command")
                args = sc.get("args", [])
                env = sc.get("env")
                if cmd:
                    conn = MCPServerConnection(name, cmd, args, env)
                    if conn.start():
                        self.servers[name] = conn
                        print(f"Connected to MCP Server: {name}")
        except Exception as e:
            print(f"Error loading MCP config: {e}")

    def get_all_tools(self) -> List[Dict[str, Any]]:
        """Retrieve all tools from all active MCP Servers."""
        all_tools = []
        for server_name, conn in self.servers.items():
            for t in conn.list_tools():
                # Decorate tool name to avoid conflicts, e.g., weather_get_forecast
                t_copy = t.copy()
                t_copy["server_name"] = server_name
                t_copy["original_name"] = t["name"]
                t_copy["name"] = f"mcp_{server_name}_{t['name']}"
                all_tools.append(t_copy)
        return all_tools

    def execute_tool(self, decorated_name: str, arguments: Dict[str, Any]) -> str:
        """Find and execute the given decorated MCP tool."""
        # decorated_name looks like mcp_weather_get_forecast
        parts = decorated_name.split("_")
        if len(parts) < 3 or parts[0] != "mcp":
            return f"Error: Tool name '{decorated_name}' does not match MCP naming convention."
        
        # Recover server name and tool name
        # Since server name can contain underscores, let's look for matching servers
        server_name = None
        for s_name in self.servers.keys():
            if decorated_name.startswith(f"mcp_{s_name}_"):
                server_name = s_name
                break
                
        if not server_name:
            return f"Error: No MCP server matches tool name '{decorated_name}'."
            
        tool_name = decorated_name[len(f"mcp_{server_name}_"):]
        conn = self.servers[server_name]
        return conn.call_tool(tool_name, arguments)

    def shutdown(self):
        for conn in self.servers.values():
            conn.stop()
        self.servers.clear()
