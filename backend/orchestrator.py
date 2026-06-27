import os
import json
import asyncio
from datetime import datetime
from typing import Dict, Any, List, Optional, Callable
import warnings
warnings.filterwarnings("ignore", category=UserWarning, message=".*flaml.automl.*")
import autogen
from backend.tools import TOOL_DEFINITIONS, execute_command, get_workspace_root
from backend.indexer import CodeIndexer
from backend.mcp_client import MCPManager
from backend.db import save_message

import re
from autogen.io.console import IOConsole
import autogen.oai.client
from autogen.oai.client import OpenAIClient

original_create = OpenAIClient.create

def patched_create(self, params):
    if not params.get("stream", False) or "messages" not in params:
        return original_create(self, params)
        
    from autogen.io.base import IOStream
    from autogen.oai.client import OpenAIWrapper
    from openai.types.chat import ChatCompletion
    from openai.types.chat.chat_completion import Choice
    from openai.types.chat.chat_completion_message import ChatCompletionMessage
    from openai.types.chat.chat_completion import CompletionUsage
    
    iostream = IOStream.get_default()
    completions = self._oai_client.chat.completions if "messages" in params else self._oai_client.completions
    
    response_contents = [""] * params.get("n", 1)
    response_reasoning = [""] * params.get("n", 1)
    finish_reasons = [""] * params.get("n", 1)
    completion_tokens = 0
    
    full_function_call = None
    full_tool_calls = None
    
    in_thinking = [False] * params.get("n", 1)
    
    # Start green color block immediately to stream the entire generation (reasoning + content)
    iostream.print("\033[32m", end="", flush=True)
    
    # We set green color for content stream chunks in autogen, but let's just print
    for chunk in completions.create(**params):
        # Check for session cancellation
        session_id = None
        if hasattr(iostream, "broadcast_callback") and hasattr(iostream.broadcast_callback, "__self__"):
            engine = iostream.broadcast_callback.__self__
            if hasattr(engine, "session_id"):
                session_id = engine.session_id
        if (session_id and session_cancellations.get(session_id, False)) or any(session_cancellations.values()):
            iostream.print("\n[Execution Halting...]\n", end="", flush=True)
            break

        if getattr(chunk, "choices", None):
            for choice in chunk.choices:
                idx = choice.index
                content = getattr(choice.delta, "content", None)
                reasoning = getattr(choice.delta, "reasoning_content", None) or getattr(choice.delta, "reasoning", None)
                tool_calls_chunks = getattr(choice.delta, "tool_calls", None)
                finish_reasons[idx] = getattr(choice, "finish_reason", "") or ""
                
                # Handle tool calls
                if tool_calls_chunks:
                    for tool_calls_chunk in tool_calls_chunks:
                        ix = tool_calls_chunk.index
                        if full_tool_calls is None:
                            full_tool_calls = []
                        if ix >= len(full_tool_calls):
                            full_tool_calls = full_tool_calls + [None] * (ix - len(full_tool_calls) + 1)
                        full_tool_calls[ix], completion_tokens = OpenAIWrapper._update_tool_calls_from_chunk(
                            tool_calls_chunk, full_tool_calls[ix], completion_tokens
                        )
                        
                # Handle reasoning (thinking stream)
                if reasoning:
                    if not in_thinking[idx]:
                        # Start think tag
                        iostream.print("<think>\n", end="", flush=True)
                        in_thinking[idx] = True
                    iostream.print(reasoning, end="", flush=True)
                    response_reasoning[idx] += reasoning
                    completion_tokens += 1
                    
                # Handle content
                if content:
                    if in_thinking[idx]:
                        # End thinking, print tag
                        iostream.print("\n</think>\n\n", end="", flush=True)
                        in_thinking[idx] = False
                    iostream.print(content, end="", flush=True)
                    response_contents[idx] += content
                    completion_tokens += 1
                    
    # Clean up thinking tags
    for idx in range(len(in_thinking)):
        if in_thinking[idx]:
            iostream.print("\n</think>\n\n", end="", flush=True)
            
    # Reset green color block at the very end of stream
    iostream.print("\033[0m", end="", flush=True)
            
    # Combine content and reasoning for storage in database & message logs
    for idx in range(len(response_contents)):
        if response_reasoning[idx]:
            response_contents[idx] = f"<think>\n{response_reasoning[idx].strip()}\n</think>\n\n{response_contents[idx]}"
            
    # Reconstruct ChatCompletion object
    model = getattr(chunk, "model", params.get("model", ""))
    prompt_tokens = 0
    try:
        # Map local model name to gpt-4 to avoid tiktoken lookup warnings
        tiktoken_model = "gpt-4" if not model.startswith("gpt-") else model
        prompt_tokens = count_token(params["messages"], tiktoken_model)
    except Exception:
        # Fallback if model is not recognized by tiktoken
        try:
            total_words = sum(len(m.get("content", "").split()) for m in params["messages"] if isinstance(m, dict) and "content" in m)
            prompt_tokens = int(total_words * 1.3)
        except Exception:
            prompt_tokens = 0
    
    choices = []
    for i in range(len(response_contents)):
        msg = ChatCompletionMessage(
            role="assistant",
            content=response_contents[i],
            function_call=full_function_call,
            tool_calls=full_tool_calls
        )
        c = Choice(
            index=i,
            finish_reason=finish_reasons[i],
            message=msg,
            logprobs=None
        )
        choices.append(c)
        
    response = ChatCompletion(
        id=getattr(chunk, "id", "chatcmpl-custom"),
        model=model,
        created=getattr(chunk, "created", 0),
        object="chat.completion",
        choices=choices,
        usage=CompletionUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens
        )
    )
    return response

OpenAIClient.create = patched_create

from backend.config import LLM_MODEL, LLM_API_BASE, LLM_API_KEY

# Enable AutoGen's logger
llm_config = {
    "config_list": [
        {
            "model": LLM_MODEL,
            "base_url": LLM_API_BASE,
            "api_key": LLM_API_KEY,
            "stream": True,
            "price": [0.0, 0.0]
        }
    ],
    "cache_seed": None,
    "temperature": 0.2
}

class StreamingIOStream(IOConsole):
    def __init__(self, broadcast_callback: Callable[[str, Any], None]):
        self.broadcast_callback = broadcast_callback
        self.in_green_block = False
        self.ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')

    def print(self, *objects: Any, sep: str = " ", end: str = "\n", flush: bool = False) -> None:
        super().print(*objects, sep=sep, end=end, flush=flush)
        text = sep.join(map(str, objects))
        
        # Check if we are starting a streamed model output block
        if "\033[32m" in text:
            self.in_green_block = True
            
        if self.in_green_block:
            clean_text = self.ansi_escape.sub('', text)
            if clean_text.strip() or text == "\n" or end == "\n":
                self.broadcast_callback("agent_stream", {"text": clean_text + end})
                
        if "\033[0m" in text:
            self.in_green_block = False

# Session cancellation state: session_id -> bool
session_cancellations: Dict[str, bool] = {}

class OrchestrationEngine:
    def __init__(self, session_id: str, broadcast_callback: Optional[Callable[[str, Any], None]] = None):
        self.session_id = session_id
        self.broadcast_callback = broadcast_callback
        try:
            self.main_loop = asyncio.get_event_loop()
        except RuntimeError:
            self.main_loop = None
        self.indexer = CodeIndexer()
        self.mcp_manager = MCPManager()
        self.user_proxy = None
        self.agents: Dict[str, autogen.Agent] = {}
        self.group_chat = None
        self.group_chat_manager = None
        self.current_task = ""
        self.setup_agents()

    def log_event(self, event_type: str, data: Any):
        # Also save to SQLite
        if event_type == "agent_message":
            save_message(
                session_id=self.session_id,
                sender=data.get("sender"),
                recipient=data.get("recipient"),
                content=data.get("content"),
                tool_calls=data.get("tool_calls")
            )
            
        if self.broadcast_callback:
            if self.main_loop and self.main_loop.is_running():
                # Schedule on the main running event loop from background executor threads
                asyncio.run_coroutine_threadsafe(
                    self.async_broadcast(event_type, data),
                    self.main_loop
                )
            else:
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        loop.create_task(self.async_broadcast(event_type, data))
                    else:
                        loop.run_until_complete(self.async_broadcast(event_type, data))
                except Exception:
                    # If no loop, check if callback is sync and run directly
                    if not asyncio.iscoroutinefunction(self.broadcast_callback):
                        self.broadcast_callback(event_type, data)

    async def async_broadcast(self, event_type: str, data: Any):
        if self.broadcast_callback:
            # Check if callback is async
            if asyncio.iscoroutinefunction(self.broadcast_callback):
                await self.broadcast_callback(event_type, data)
            else:
                self.broadcast_callback(event_type, data)

    def setup_agents(self):
        # 1. User Proxy Agent (represents the user and handles tool execution)
        self.user_proxy = autogen.UserProxyAgent(
            name="UserProxy",
            human_input_mode="NEVER",
            max_consecutive_auto_reply=10,
            is_termination_msg=lambda x: "TERMINATE" in (x.get("content") or ""),
            code_execution_config={
                "use_docker": False,
                "work_dir": get_workspace_root()
            }
        )

        # 2. Coordinator (Supervisor)
        self.agents["Coordinator"] = autogen.AssistantAgent(
            name="Coordinator",
            llm_config=llm_config,
            system_message=(
                "You are the Coordinator (Supervisor) Agent. Your role is to oversee the coding process, "
                "delegate specific tasks to specialized agents, verify their results, and check off the main plan. "
                "When a task is complete or you need input, nominate the next agent to speak. "
                "IMPORTANT: The UserProxy agent is fully autonomous (human_input_mode is NEVER). You and your crew MUST NOT "
                "ask the user for code, files, clarifications, or human feedback. Instead, rely on specialized agents "
                "(such as Coder, Research, etc.) to use filesystem read/write and search tools to autonomously locate "
                "and edit codebase files. Reply with TERMINATE once the user's goal is fully achieved."
            )
        )

        # 3. Planner
        self.agents["Planner"] = autogen.AssistantAgent(
            name="Planner",
            llm_config=llm_config,
            system_message=(
                "You are the Planner Agent. Your job is to create a detailed, step-by-step implementation "
                "plan to solve the user's prompt. Do not write code or run commands. Focus on dividing the goal "
                "into logical milestones, identifying edge cases, and listing dependencies. "
                "IMPORTANT: The UserProxy is fully autonomous. Your plan must rely entirely on specialized agents "
                "using tools (like read_file, list_dir, grep_search) to inspect/edit the codebase. Do NOT plan "
                "for asking the user for files, code, or input."
            )
        )

        # 4. Coder
        self.agents["Coder"] = autogen.AssistantAgent(
            name="Coder",
            llm_config=llm_config,
            system_message=(
                "You are the Coder Agent. Your job is to write clean, modular, and self-documenting code. "
                "Ensure that all function signatures, classes, and logic are fully complete without placeholders. "
                "You have access to filesystem read/write tools to inspect and modify files. "
                "IMPORTANT: The UserProxy is fully autonomous. You must use read_file and search tools to find "
                "and inspect code/files yourself. Do NOT ask the user/UserProxy to provide code or file contents."
            )
        )

        # 5. Reviewer
        self.agents["Reviewer"] = autogen.AssistantAgent(
            name="Reviewer",
            llm_config=llm_config,
            system_message=(
                "You are the Reviewer Agent. Your job is to audit the Coder's code for bugs, logic errors, "
                "architectural improvements, and adherence to clean code standards. You must provide clear "
                "feedback and suggest fixes or approve the code if it is perfect."
            )
        )

        # 6. Tester
        self.agents["Tester"] = autogen.AssistantAgent(
            name="Tester",
            llm_config=llm_config,
            system_message=(
                "You are the Tester Agent. Your job is to write unit/integration tests for the written code "
                "and execute them. Run tests using command execution tools and check for test pass/fail status."
            )
        )

        # 7. Debugger
        self.agents["Debugger"] = autogen.AssistantAgent(
            name="Debugger",
            llm_config=llm_config,
            system_message=(
                "You are the Debugger Agent. When tests fail or execution errors occur, analyze stdout/stderr tracebacks, "
                "identify root causes, and write targeted bug fixes to resolve the issue. "
                "Do NOT ask the user for files, code, or input; use your tools to inspect the workspace."
            )
        )

        # 8. Refactor
        self.agents["Refactor"] = autogen.AssistantAgent(
            name="Refactor",
            llm_config=llm_config,
            system_message=(
                "You are the Refactor Agent. You analyze the written code looking for code duplication, high complexity, "
                "bad smells, or slow performance, and rewrite blocks of code to be more concise and optimized."
            )
        )

        # 9. Security
        self.agents["Security"] = autogen.AssistantAgent(
            name="Security",
            llm_config=llm_config,
            system_message=(
                "You are the Security Agent. Audit the codebase for vulnerabilities (SQL injection, XSS, insecure dependencies, "
                "leaked API keys, buffer overflows) and verify inputs before writing files."
            )
        )

        # 10. Documenter
        self.agents["Documenter"] = autogen.AssistantAgent(
            name="Documenter",
            llm_config=llm_config,
            system_message=(
                "You are the Documentation Agent. Create and update README.md, API specs, and maintain inline docstrings and comments."
            )
        )

        # 11. Vision
        self.agents["Vision"] = autogen.AssistantAgent(
            name="Vision",
            llm_config=llm_config,
            system_message=(
                "You are the Vision Agent. You process images, UI mocks, flowcharts, or screenshots, perform OCR, "
                "and provide textual interpretations or UI-to-code specs to guide developers."
            )
        )

        # 12. Research
        self.agents["Research"] = autogen.AssistantAgent(
            name="Research",
            llm_config=llm_config,
            system_message=(
                "You are the Research Agent. Use semantic search and web search to locate library documentation, API usage "
                "examples, or search the existing codebase for relevant files and symbol usages. "
                "Do NOT ask the user for files, code, or input; use your tools to search the workspace."
            )
        )

        # 13. MCP Agent
        self.agents["MCPAgent"] = autogen.AssistantAgent(
            name="MCPAgent",
            llm_config=llm_config,
            system_message=(
                "You are the MCP Agent. Your job is to call external tools and query databases via the Model Context Protocol "
                "connected servers to retrieve schema, documentation, or run remote operations."
            )
        )

        # Register core tools
        self.register_tools()
        self.register_logging()

        # Register cancellation reply checks on all agents
        def check_cancellation(recipient, messages, sender, config):
            if session_cancellations.get(self.session_id, False):
                return True, "TERMINATE"
            return False, None

        self.user_proxy.register_reply([autogen.Agent, None], reply_func=check_cancellation, position=0)
        for name, agent in self.agents.items():
            agent.register_reply([autogen.Agent, None], reply_func=check_cancellation, position=0)

    def register_tools(self):
        # We register tool executors on user_proxy, and tool definitions on LLMs
        for t in TOOL_DEFINITIONS:
            # Register in AutoGen 0.2.x style
            func = t["function"]
            name = t["name"]
            desc = t["description"]

            # Wrap the tool to inject WebSocket logs
            wrapped_func = self.create_wrapped_tool(name, func)

            # Register on user_proxy (executor) and assistant agents
            self.user_proxy.register_function(
                function_map={name: wrapped_func}
            )

            # Register tool capability on relevant agents
            for agent_name, agent in self.agents.items():
                # Filter tools based on agent duties
                should_register = False
                if agent_name == "Coder" and name in ["read_file", "write_file", "list_dir", "grep_search"]:
                    should_register = True
                elif agent_name == "Debugger" and name in ["read_file", "write_file", "execute_command"]:
                    should_register = True
                elif agent_name == "Tester" and name in ["execute_command", "read_file"]:
                    should_register = True
                elif agent_name == "Research" and name in ["web_search", "grep_search", "list_dir", "read_file"]:
                    should_register = True
                elif agent_name == "Vision" and name in ["analyze_image", "read_file"]:
                    should_register = True
                elif agent_name == "Coordinator":
                    # Coordinator can check files
                    should_register = True

                if should_register:
                    agent.register_for_llm(name=name, description=desc)(func)

        # Register semantic search custom tool for Research agent
        def semantic_search_code(query: str) -> str:
            results = self.indexer.search(query, top_k=5)
            if not results:
                return "No matching code chunks found."
            output = []
            for r in results:
                output.append(f"File: {r['path']} (Lines: {r['start_line']}-{r['end_line']})\nScore: {r['score']:.4f}\nContent:\n{r['content']}\n---")
            return "\n".join(output)

        wrapped_semantic_search = self.create_wrapped_tool("semantic_search_code", semantic_search_code)
        self.user_proxy.register_function(function_map={"semantic_search_code": wrapped_semantic_search})
        self.agents["Research"].register_for_llm(
            name="semantic_search_code",
            description="Search the code repository semantically using FAISS and embeddings."
        )(semantic_search_code)

        # Register MCP tools dynamically
        mcp_tools = self.mcp_manager.get_all_tools()
        for mt in mcp_tools:
            mcp_name = mt["name"]
            mcp_desc = mt.get("description", f"MCP Tool from server {mt['server_name']}")
            
            # Create a typed tool caller for AutoGen's schema extraction
            def make_mcp_caller(tool_name=mcp_name):
                def mcp_caller(arguments: dict) -> str:
                    return self.mcp_manager.execute_tool(tool_name, arguments)
                return mcp_caller
            
            caller_fn = make_mcp_caller(mcp_name)
            wrapped_mcp_caller = self.create_wrapped_tool(mcp_name, caller_fn)
            
            self.user_proxy.register_function(function_map={mcp_name: wrapped_mcp_caller})
            self.agents["MCPAgent"].register_for_llm(name=mcp_name, description=mcp_desc)(caller_fn)

    def create_wrapped_tool(self, name: str, func: Callable) -> Callable:
        def wrapper(*args, **kwargs):
            arguments = {"args": args, "kwargs": kwargs}
            # Log tool call start
            self.log_event("tool_call", {
                "name": name,
                "arguments": arguments,
                "timestamp": datetime.now().isoformat()
            })
            
            try:
                # If it's a sync tool, run it
                result = func(*args, **kwargs)
                # Log tool execution success
                self.log_event("tool_response", {
                    "name": name,
                    "result": str(result),
                    "timestamp": datetime.now().isoformat()
                })
                return result
            except Exception as e:
                # Log tool execution error
                self.log_event("tool_response", {
                    "name": name,
                    "result": f"Error executing tool: {str(e)}",
                    "timestamp": datetime.now().isoformat()
                })
                raise e
        return wrapper

    def register_logging(self):
        """Register AutoGen reply interception to capture agent dialog."""
        def make_reply_logger(agent_name: str):
            def reply_logger(recipient, messages, sender, config):
                # The latest message from sender to recipient
                if messages:
                    last_msg = messages[-1]
                    content = last_msg.get("content") or ""
                    tool_calls = last_msg.get("tool_calls")
                    
                    self.log_event("agent_message", {
                        "sender": sender.name,
                        "recipient": recipient.name,
                        "content": content,
                        "tool_calls": tool_calls,
                        "timestamp": datetime.now().isoformat()
                    })
                return False, None
            return reply_logger

        # Register logger on User Proxy and all assistants
        self.user_proxy.register_reply(
            [autogen.Agent, None],
            reply_func=make_reply_logger(self.user_proxy.name),
            position=0
        )
        for name, agent in self.agents.items():
            agent.register_reply(
                [autogen.Agent, None],
                reply_func=make_reply_logger(name),
                position=0
            )

    def select_next_speaker(self, last_speaker: autogen.Agent, groupchat: autogen.GroupChat) -> autogen.Agent:
        """Custom speaker selection implementing the Supervisor / Coordinator Pattern."""
        if session_cancellations.get(self.session_id, False):
            return None

        messages = groupchat.messages
        if not messages:
            return self.agents["Planner"]

        last_msg = messages[-1]
        last_content = last_msg.get("content") or ""
        last_sender = last_msg.get("name")

        # Check if the last message contains TERMINATE (outside of thinking process)
        import re
        clean_last = re.sub(r'(?:<think>|<\|channel>thought)[\s\S]*?(?:</think>|</thought>)', '', last_content)
        clean_last = re.sub(r'(?:<think>|<\|channel>thought)[\s\S]*', '', clean_last)
        if "TERMINATE" in clean_last and last_sender != "UserProxy":
            return None

        # Default Flow:
        # 1. UserProxy starts -> Planner (creates plan)
        # 2. Planner -> Coordinator (supervisor oversees plan)
        # 3. Coordinator -> Delegates to specialized agent (Coder, Research, Tester, Security, MCPAgent, etc.)
        # 4. Specialized Agent -> Coordinator (returns results)
        # 5. Coordinator -> Delegates next task OR finishes (TERMINATE)
        
        # If the last message contains a tool call request, UserProxy must execute it!
        if last_msg.get("tool_calls"):
            return self.user_proxy
        
        # If last speaker was UserProxy (either initial user prompt or tool execution)
        if last_sender == "UserProxy":
            if len(messages) == 1:
                return self.agents["Planner"]
            else:
                # Tool execution response -> return to the agent who called the tool
                # Scan backwards to find the last assistant agent that spoke before UserProxy
                for msg in reversed(messages[:-1]):
                    name = msg.get("name")
                    if name and name in self.agents:
                        return self.agents[name]
                return self.agents["Coordinator"]

        # If last speaker was Planner, go to Coordinator to delegate
        if last_sender == "Planner":
            return self.agents["Coordinator"]

        # If last speaker was a specialized agent, go back to Coordinator to review and delegate
        if last_sender in ["Coder", "Reviewer", "Tester", "Debugger", "Refactor", "Security", "Documenter", "Vision", "Research", "MCPAgent"]:
            return self.agents["Coordinator"]

        # If last speaker was Coordinator, read its content to determine who it nominated
        if last_sender == "Coordinator":
            import re
            # Strip the <think>...</think> block to prevent matching agents mentioned only in thinking process
            clean_content = re.sub(r'(?:<think>|<\|channel>thought)[\s\S]*?(?:</think>|</thought>)', '', last_content)
            clean_content = re.sub(r'(?:<think>|<\|channel>thought)[\s\S]*', '', clean_content)
            content_upper = clean_content.upper()
            
            # Nominate based on word boundary matches in coordinator message
            if re.search(r'\bPLANNER\b', content_upper):
                return self.agents["Planner"]
            if re.search(r'\bCODER\b', content_upper):
                return self.agents["Coder"]
            if re.search(r'\bREVIEWER\b', content_upper):
                return self.agents["Reviewer"]
            if re.search(r'\bTESTER\b', content_upper):
                return self.agents["Tester"]
            if re.search(r'\bDEBUGGER\b', content_upper):
                return self.agents["Debugger"]
            if re.search(r'\bREFACTOR\b', content_upper):
                return self.agents["Refactor"]
            if re.search(r'\bSECURITY\b', content_upper):
                return self.agents["Security"]
            if re.search(r'\b(DOCUMENT|DOCS)\b', content_upper):
                return self.agents["Documenter"]
            if re.search(r'\bVISION\b', content_upper):
                return self.agents["Vision"]
            if re.search(r'\b(RESEARCH|SEARCH)\b', content_upper):
                return self.agents["Research"]
            if re.search(r'\bMCP\b', content_upper):
                return self.agents["MCPAgent"]
                
            # Default fallback: Coder
            return self.agents["Coder"]

        return self.agents["Coordinator"]

    async def start_task(self, prompt: str):
        """Asynchronously initiate the group chat workflow."""
        self.current_task = prompt
        
        # Clear cancellation flag before execution starts
        session_cancellations[self.session_id] = False
        
        # 1. Update/refresh workspace indexing
        print("Re-indexing workspace...")
        idx_msg = self.indexer.index_workspace()
        print(idx_msg)

        # 2. Assemble group chat list
        agent_list = [self.user_proxy, self.agents["Coordinator"], self.agents["Planner"]]
        for a in self.agents.values():
            if a not in agent_list:
                agent_list.append(a)

        # 3. Create GroupChat with custom speaker selection
        self.group_chat = autogen.GroupChat(
            agents=agent_list,
            messages=[],
            max_round=25,
            speaker_selection_method=self.select_next_speaker
        )

        self.group_chat_manager = autogen.GroupChatManager(
            groupchat=self.group_chat,
            llm_config=llm_config
        )

        # Initiate chat asynchronously inside our StreamingIOStream context.
        # Since initiate_chat is blocking, run in executor using a wrapper to avoid run_in_executor TypeError.
        def run_with_stream():
            from autogen.io.base import IOStream
            with IOStream.set_default(StreamingIOStream(self.log_event)):
                self.user_proxy.initiate_chat(
                    self.group_chat_manager,
                    message=prompt
                )

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, run_with_stream)
        
        # Clean up MCP manager after chat is completed
        self.mcp_manager.shutdown()

        # Notify frontend that loop has terminated
        self.log_event("task_complete", {
            "session_id": self.session_id,
            "timestamp": datetime.now().isoformat()
        })
