<script lang="ts">
  import labels from './labels.json';
  import { onMount } from 'svelte';
  import { fade, slide, fly } from 'svelte/transition';
  import MonacoEditor from './lib/MonacoEditor.svelte';
  import { 
    Folder, FileCode, History, Bot, Play, Send, Save, 
    Terminal, Plus, Trash2, Eye, RefreshCw, Network, 
    GitBranch, ShieldCheck, FileText, Image, CheckCircle,
    Sliders, Cpu, Sparkles, Copy, Settings, X, Activity,
    ChevronRight, HelpCircle
  } from 'lucide-svelte';

  // State management
  let sessions: any[] = [];
  let currentSessionId: string = '';
  let sessionNameInput: string = '';
  let messages: any[] = [];
  let fileTree: any[] = [];
  let selectedFile: string = '';
  let selectedContent: string = '';
  let promptText: string = '';
  let activeAgent: string = 'Idle';
  let activeAgentStatus: string = 'Waiting for task...';
  let isTaskRunning: boolean = false;
  
  // Staged files review state
  let stagedFiles: Record<string, { original: string, current: string }> = {};
  
  // Project root directory variables
  let projectRoot: string = '';
  let projectRootInput: string = '';
  let isEditingRoot: boolean = false;
  
  // Tabs & sidebar views
  let activeTab: 'files' | 'history' | 'agents' | 'graph' | 'params' = 'files';
  
  // Model settings (llama.cpp style)
  let temperature = 0.2;
  let topP = 0.95;
  let maxTokens = 4096;
  let repeatPenalty = 1.1;
  let seed = -1;
  let systemPrompt = "You are an autonomous agent crew collaborating to solve tasks.";

  // Logs & analytics
  let toolLogs: any[] = [];
  let dependencyGraph: { nodes: any[], links: any[] } = { nodes: [], links: [] };
  let hoverNode: string | null = null;
  
  // Image upload
  let imageInput: HTMLInputElement;
  let uploadImageBase64: string = '';
  let uploadFileName: string = '';

  // Terminal manual execution
  let terminalCommand: string = '';
  let terminalOutput: string = '';
  let runningTerminal: boolean = false;

  // Websocket connection
  let ws: WebSocket | null = null;

  // Configuration variables
  let llmModelName: string = 'Loading...';

  // Dynamic simulation for stream speed (llama.cpp style)
  let currentSpeed = 0.0;
  let statsInterval: any = null;

  // Track if stream is occurring
  $: isStreaming = messages.length > 0 && messages[messages.length - 1].streaming;
  
  $: if (!isTaskRunning) {
    if (messages.length > 0 && messages[messages.length - 1].streaming) {
      messages[messages.length - 1].streaming = false;
      messages = [...messages];
    }
  }
  
  $: if (isStreaming) {
    if (!statsInterval) {
      statsInterval = setInterval(() => {
        currentSpeed = parseFloat((28 + Math.random() * 9).toFixed(1));
      }, 400);
    }
  } else {
    if (statsInterval) {
      clearInterval(statsInterval);
      statsInterval = null;
    }
    currentSpeed = 0.0;
  }

  // Agents list for graph display
  const AGENTS_LIST = [
    { name: "Coordinator", desc: "Orchestrates execution turns & validates deliverables", role: "Supervisor" },
    { name: "Planner", desc: "Formulates step-by-step roadmap documents with task dependencies", role: "Planning" },
    { name: "Coder", desc: "Writes complete, production-ready code with no placeholders", role: "Execution" },
    { name: "Reviewer", desc: "Audits syntax, architecture logic, and standard compliance", role: "Quality" },
    { name: "Tester", desc: "Writes and runs unit/integration tests dynamically", role: "Testing" },
    { name: "Debugger", desc: "Acts on stack traces, exceptions, and execution output logs", role: "Fixing" },
    { name: "Refactor", desc: "Optimizes algorithmic complexity and code smell patterns", role: "Optimizing" },
    { name: "Security", desc: "Checks for injections, key leaks, and input sanitization", role: "Auditing" },
    { name: "Documenter", desc: "Generates project manuals, READMEs, and inline documentation", role: "Writing" },
    { name: "Vision", desc: "Processes images and screenshots for graphic visual feedback", role: "Multimodal" },
    { name: "Research", desc: "Searches documentation libraries and performs codebase greps", role: "Discovery" },
    { name: "MCPAgent", desc: "Executes client tool integration endpoints over Model Context Protocol", role: "Integrations" }
  ];

  // Assign distinct aesthetic colors to each agent
  function getAgentTheme(name: string) {
    const themes: Record<string, { badge: string, border: string, text: string, bg: string }> = {
      'UserProxy': { badge: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/25', border: 'border-emerald-500/30', text: 'text-emerald-400', bg: 'bg-emerald-950/20' },
      'Coordinator': { badge: 'bg-violet-500/10 text-violet-400 border-violet-500/25', border: 'border-violet-500/30', text: 'text-violet-400', bg: 'bg-violet-950/20' },
      'Planner': { badge: 'bg-amber-500/10 text-amber-400 border-amber-500/25', border: 'border-amber-500/30', text: 'text-amber-400', bg: 'bg-amber-950/20' },
      'Coder': { badge: 'bg-blue-500/10 text-blue-400 border-blue-500/25', border: 'border-blue-500/30', text: 'text-blue-400', bg: 'bg-blue-950/20' },
      'Reviewer': { badge: 'bg-teal-500/10 text-teal-400 border-teal-500/25', border: 'border-teal-500/30', text: 'text-teal-400', bg: 'bg-teal-950/20' },
      'Tester': { badge: 'bg-orange-500/10 text-orange-400 border-orange-500/25', border: 'border-orange-500/30', text: 'text-orange-400', bg: 'bg-orange-950/20' },
      'Debugger': { badge: 'bg-rose-500/10 text-rose-400 border-rose-500/25', border: 'border-rose-500/30', text: 'text-rose-400', bg: 'bg-rose-950/20' },
      'Refactor': { badge: 'bg-indigo-500/10 text-indigo-400 border-indigo-500/25', border: 'border-indigo-500/30', text: 'text-indigo-400', bg: 'bg-indigo-950/20' },
      'Security': { badge: 'bg-red-500/10 text-red-400 border-red-500/25', border: 'border-red-500/30', text: 'text-red-400', bg: 'bg-red-950/20' },
      'Documenter': { badge: 'bg-cyan-500/10 text-cyan-400 border-cyan-500/25', border: 'border-cyan-500/30', text: 'text-cyan-400', bg: 'bg-cyan-950/20' },
      'Vision': { badge: 'bg-fuchsia-500/10 text-fuchsia-400 border-fuchsia-500/25', border: 'border-fuchsia-500/30', text: 'text-fuchsia-400', bg: 'bg-fuchsia-950/20' },
      'Research': { badge: 'bg-sky-500/10 text-sky-400 border-sky-500/25', border: 'border-sky-500/30', text: 'text-sky-400', bg: 'bg-sky-950/20' },
      'MCPAgent': { badge: 'bg-pink-500/10 text-pink-400 border-pink-500/25', border: 'border-pink-500/30', text: 'text-pink-400', bg: 'bg-pink-950/20' }
    };
    return themes[name] || { badge: 'bg-slate-500/10 text-slate-400 border-slate-500/25', border: 'border-slate-800', text: 'text-slate-400', bg: 'bg-slate-900/20' };
  }

  $: activeAgentTheme = getAgentTheme(activeAgent);

  // Fetch backend configuration
  async function fetchConfig() {
    try {
      const res = await fetch('/api/config');
      if (res.ok) {
        const data = await res.json();
        llmModelName = data.llm_model;
      }
    } catch (e) {
      console.error("Failed to load backend config:", e);
    }
  }

  // Load basic data
  onMount(async () => {
    await fetchConfig();
    await fetchProjectRoot();
    await fetchSessions();
    await fetchFileTree();
    await fetchGraph();
    await fetchStagedEdits();

    // Register dynamic copy button helper on global window context
    (window as any).copyToClipboard = (btn: HTMLButtonElement) => {
      const b64Data = btn.getAttribute('data-code');
      if (b64Data) {
        try {
          const rawCode = decodeURIComponent(atob(b64Data));
          navigator.clipboard.writeText(rawCode).then(() => {
            const label = btn.querySelector('span');
            if (label) {
              const oldText = label.textContent;
              label.textContent = 'Copied!';
              btn.classList.add('bg-emerald-600/30', 'text-emerald-400');
              setTimeout(() => {
                label.textContent = oldText;
                btn.classList.remove('bg-emerald-600/30', 'text-emerald-400');
              }, 2000);
            }
          });
        } catch (err) {
          console.error('Failed to copy text: ', err);
        }
      }
    };
  });

  async function fetchProjectRoot() {
    try {
      const res = await fetch('/api/project_root');
      const data = await res.json();
      projectRoot = data.path;
      projectRootInput = data.path;
    } catch (e) {
      console.error(e);
    }
  }

  async function updateProjectRoot() {
    if (!projectRootInput.trim()) return;
    try {
      const res = await fetch('/api/project_root', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: projectRootInput })
      });
      if (res.ok) {
        const data = await res.json();
        projectRoot = data.path;
        projectRootInput = data.path;
        isEditingRoot = false;
        
        selectedFile = '';
        selectedContent = '';
        await fetchSessions();
        await fetchFileTree();
        await fetchGraph();
        alert("Workspace path altered: " + data.path);
      } else {
        const errorData = await res.json();
        alert("Error mapping path: " + (errorData.detail || "Unknown"));
      }
    } catch (e) {
      alert("Connection failure: " + e);
    }
  }

  async function fetchSessions() {
    try {
      const res = await fetch('/api/sessions');
      sessions = await res.json();
      if (sessions.length > 0 && !currentSessionId) {
        selectSession(sessions[0].id);
      }
    } catch (e) {
      console.error(e);
    }
  }

  async function createSession() {
    const name = sessionNameInput.trim() || `Console run - ${new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}`;
    try {
      const res = await fetch('/api/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name })
      });
      const data = await res.json();
      sessionNameInput = '';
      await fetchSessions();
      selectSession(data.id);
    } catch (e) {
      console.error(e);
    }
  }

  async function deleteSession(id: string) {
    if (confirm("Permanently wipe session conversation history?")) {
      try {
        await fetch(`/api/sessions/${id}`, { method: 'DELETE' });
        if (currentSessionId === id) {
          currentSessionId = '';
          messages = [];
        }
        await fetchSessions();
      } catch (e) {
        console.error(e);
      }
    }
  }

  async function selectSession(id: string) {
    currentSessionId = id;
    toolLogs = [];
    activeAgent = 'Idle';
    activeAgentStatus = 'Ready';
    
    try {
      const res = await fetch(`/api/sessions/${id}/messages`);
      messages = await res.json();
    } catch (e) {
      console.error(e);
    }

    connectWebSocket(id);
  }

  function connectWebSocket(sessionId: string) {
    if (!sessionId) return;
    if (ws) {
      ws.close();
    }

    const loc = window.location;
    const protocol = loc.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${loc.host}/api/ws/${sessionId}`;
    
    ws = new WebSocket(wsUrl);

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      const { event: eventType, data } = msg;

      if (eventType === "agent_stream") {
        const text = data.text;
        if (messages.length > 0 && messages[messages.length - 1].streaming) {
          messages[messages.length - 1].content += text;
          messages = [...messages];
        } else {
          messages = [...messages, {
            sender: activeAgent !== 'Idle' ? activeAgent : 'Agent',
            recipient: '',
            content: text,
            timestamp: new Date().toISOString(),
            streaming: true
          }];
        }
        setTimeout(scrollChat, 30);
      } else if (eventType === "agent_message") {
        if (messages.length > 0 && messages[messages.length - 1].streaming) {
          messages = messages.slice(0, -1);
        }
        messages = [...messages, data];
        activeAgent = data.sender;
        activeAgentStatus = `Replying to ${data.recipient || 'Group'}`;
        setTimeout(scrollChat, 50);
      } else if (eventType === "tool_call") {
        activeAgentStatus = `Running tool ${data.name}...`;
        toolLogs = [{
          type: 'call',
          name: data.name,
          args: data.arguments,
          timestamp: data.timestamp
        }, ...toolLogs];
      } else if (eventType === "tool_response") {
        activeAgentStatus = `Tool execution complete.`;
        toolLogs = [{
          type: 'response',
          name: data.name,
          result: data.result,
          timestamp: data.timestamp
        }, ...toolLogs];
        
        if (data.name === "write_file") {
          handleFileWriteCompletion();
        }
      } else if (eventType === "task_complete") {
        isTaskRunning = false;
        activeAgent = 'Idle';
        activeAgentStatus = 'Ready';
        fetchStagedEdits();
        fetchFileTree();
        if (selectedFile) {
          openFile(selectedFile);
        }
      }
    };

    ws.onclose = () => {
      console.log("WebSocket connection closed.");
      isTaskRunning = false;
    };

    ws.onerror = (err) => {
      console.error("WebSocket error:", err);
      isTaskRunning = false;
    };
  }

  async function fetchFileTree() {
    try {
      const res = await fetch('/api/files/tree');
      fileTree = await res.json();
    } catch (e) {
      console.error(e);
    }
  }

  async function openFile(path: string) {
    try {
      const res = await fetch(`/api/files/read?path=${encodeURIComponent(path)}`);
      const data = await res.json();
      selectedFile = path;
      selectedContent = data.content;
    } catch (e) {
      alert(`File read error: ${e}`);
    }
  }

  async function saveFile(content: string) {
    if (!selectedFile) return;
    try {
      const res = await fetch('/api/files/write', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: selectedFile, content })
      });
      if (res.ok) {
        selectedContent = content;
        fetchFileTree();
        fetchGraph();
      } else {
        const data = await res.json();
        alert(`Save action failed: ${data.detail}`);
      }
    } catch (e) {
      console.error(e);
    }
  }

  async function fetchGraph() {
    try {
      const res = await fetch('/api/indexer/graph');
      dependencyGraph = await res.json();
    } catch (e) {
      console.error(e);
    }
  }

  async function runIndexer() {
    try {
      await fetch('/api/indexer/status');
      await fetchFileTree();
      await fetchGraph();
      alert("Codebase indexing complete!");
    } catch (e) {
      alert(`Indexing execution error: ${e}`);
    }
  }

  function handleImageUpload(e: Event) {
    const target = e.target as HTMLInputElement;
    const file = target.files?.[0];
    if (file) {
      uploadFileName = file.name;
      const reader = new FileReader();
      reader.onload = () => {
        uploadImageBase64 = reader.result as string;
      };
      reader.readAsDataURL(file);
    }
  }

  async function runTerminalCommand() {
    if (!terminalCommand.trim()) return;
    runningTerminal = true;
    terminalOutput = "Launching system subprocess command...";
    try {
      const res = await fetch('/api/terminal/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: terminalCommand })
      });
      const data = await res.json();
      terminalOutput = data.output;
    } catch (e) {
      terminalOutput = `Subprocess execution error: ${e}`;
    } finally {
      runningTerminal = false;
    }
  }

  async function fetchStagedEdits() {
    try {
      const res = await fetch('/api/staged_edits');
      stagedFiles = await res.json();
    } catch (e) {
      console.error(e);
    }
  }

  async function acceptEdit(path?: string) {
    try {
      const res = await fetch('/api/staged_edits/accept', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path })
      });
      if (res.ok) {
        await fetchStagedEdits();
        await fetchFileTree();
        if (selectedFile && (!path || path === selectedFile)) {
          openFile(selectedFile);
        }
      }
    } catch (e) {
      console.error(e);
    }
  }

  async function rejectEdit(path?: string) {
    try {
      const res = await fetch('/api/staged_edits/reject', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path })
      });
      if (res.ok) {
        await fetchStagedEdits();
        await fetchFileTree();
        if (selectedFile && (!path || path === selectedFile)) {
          try {
            const readRes = await fetch(`/api/files/read?path=${encodeURIComponent(selectedFile)}`);
            if (readRes.ok) {
              const data = await readRes.json();
              selectedContent = data.content;
            } else {
              selectedFile = '';
              selectedContent = '';
            }
          } catch {
            selectedFile = '';
            selectedContent = '';
          }
        }
      }
    } catch (e) {
      console.error(e);
    }
  }

  async function handleFileWriteCompletion() {
    await fetchStagedEdits();
    await fetchFileTree();
    if (selectedFile) {
      openFile(selectedFile);
    }
  }

  // Resizing handlers for terminal drawer
  let terminalHeight = 280;
  let isResizing = false;
  let isTerminalOpen = true;

  function startResize(e: MouseEvent) {
    e.preventDefault();
    isResizing = true;
    window.addEventListener('mousemove', handleResize);
    window.addEventListener('mouseup', stopResize);
  }

  function handleResize(e: MouseEvent) {
    if (!isResizing) return;
    const containerHeight = window.innerHeight;
    const newHeight = containerHeight - e.clientY;
    
    // Limits: min 80px, max 80% of window height
    if (newHeight >= 80 && newHeight <= containerHeight * 0.8) {
      terminalHeight = newHeight;
    }
  }

  function stopResize() {
    isResizing = false;
    window.removeEventListener('mousemove', handleResize);
    window.removeEventListener('mouseup', stopResize);
  }

  async function startTask() {
    if (!promptText.trim()) return;
    if (!currentSessionId) {
      alert("Select active coding session context.");
      return;
    }

    let prompt = promptText;
    
    if (uploadImageBase64) {
      try {
        const res = await fetch('/api/files/upload_image', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            filename: uploadFileName,
            base64_content: uploadImageBase64
          })
        });
        await res.json();
        prompt += `\n\nImage file reference: [${uploadFileName}] is saved in the workspace. Please direct the Vision agent to analyze this image to solve the request.`;
      } catch (e) {
        console.error("Failed to upload image context:", e);
      }
    }

    if (selectedFile) {
      prompt += `\n\n[Active File Context]\nThe user is currently viewing/editing the file "${selectedFile}" in the editor. You can inspect it using the read_file tool or modify it using the write_file tool if relevant to the request.`;
    }

    if (ws && ws.readyState === WebSocket.OPEN) {
      isTaskRunning = true;
      ws.send(JSON.stringify({
        action: 'start_task',
        prompt: prompt
      }));
      promptText = '';
      uploadImageBase64 = '';
      uploadFileName = '';
    } else {
      alert("WS disconnected. Attempting automatic reconnection...");
      selectSession(currentSessionId);
    }
  }

  async function cancelTask() {
    if (!currentSessionId) return;
    isTaskRunning = false;
    activeAgent = 'Idle';
    activeAgentStatus = 'Ready';
    try {
      activeAgentStatus = "Halting crew execution...";
      const res = await fetch(`/api/sessions/${currentSessionId}/cancel`, { method: 'POST' });
      if (!res.ok) {
        console.error("Failed to send cancellation request.");
      }
    } catch (e) {
      console.error("Failed to cancel task:", e);
    }
  }

  function scrollChat() {
    const chat = document.getElementById('chat-container');
    if (chat) {
      chat.scrollTo({
        top: chat.scrollHeight,
        behavior: 'smooth'
      });
    }
  }

  // Syntax highlighting for code preview
  function highlightCode(code: string, lang: string): string {
    if (!code) return '';
    let html = code;
    lang = lang.toLowerCase();

    // Escape entities
    html = html
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");

    const keywords = [
      'def', 'class', 'import', 'from', 'as', 'return', 'if', 'elif', 'else', 'for', 'while', 'in', 'is', 'not', 'and', 'or', 'try', 'except', 'finally', 'with', 'lambda',
      'const', 'let', 'var', 'function', 'async', 'await', 'export', 'default', 'new', 'this', 'throw', 'typedef', 'struct', 'void', 'int', 'float', 'double', 'char', 'bool',
      'true', 'false', 'public', 'private', 'protected', 'namespace', 'fn', 'mut', 'impl', 'pub', 'match', 'select', 'case', 'break', 'continue', 'nil'
    ];

    if (['python', 'py', 'javascript', 'js', 'typescript', 'ts', 'cpp', 'c', 'rust', 'go', 'json'].includes(lang)) {
      if (lang === 'python' || lang === 'py') {
        html = html.replace(/(#.*)/g, '<span class="token-comment">$1</span>');
      } else {
        html = html.replace(/(\/\/.*)/g, '<span class="token-comment">$1</span>');
      }
      
      html = html.replace(/(['"`])(.*?)\1/g, '<span class="token-string">$&</span>');

      const keywordRegex = new RegExp(`\\b(${keywords.join('|')})\\b`, 'g');
      html = html.replace(keywordRegex, '<span class="token-keyword">$1</span>');
      html = html.replace(/\b([a-zA-Z_][a-zA-Z0-9_]*)(?=\()/g, '<span class="token-function">$1</span>');
      html = html.replace(/\b(\d+)\b/g, '<span class="token-number">$1</span>');
    } else if (['html', 'xml', 'svelte'].includes(lang)) {
      html = html.replace(/(&lt;\/?[a-zA-Z0-9:-]+)/g, '<span class="token-tag">$1</span>');
      html = html.replace(/\b([a-zA-Z0-9:-]+)(?=\s*=\s*['"])/g, '<span class="token-attr">$1</span>');
      html = html.replace(/(=)(['"])(.*?)\2/g, '$1<span class="token-string">$2$3$2</span>');
      html = html.replace(/(&lt;!--[\s\S]*?--&gt;)/g, '<span class="token-comment">$1</span>');
    }
    
    return html;
  }

  // Premium Markdown renderer with full feature set
  function formatMarkdown(text: string) {
    if (!text) return '';
    
    let parts = text.split(/(<(?:think|\|channel>thought)[\s\S]*?<\/(?:think|thought)>|<(?:think|\|channel>thought)[\s\S]*)/);
    
    let formatted = parts.map(part => {
      if (part.startsWith("<think>") || part.startsWith("<|channel>thought")) {
        let inside = part
          .replace("<think>", "")
          .replace("</think>", "")
          .replace("<|channel>thought", "")
          .replace("</thought>", "")
          .trim();
        let cleanInside = inside
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/\n/g, "<br/>");
        return `
          <div class="my-3 p-3.5 bg-brand-950/10 border-l-2 border-violet-500/40 rounded-r-xl text-slate-400 text-[11px] leading-relaxed font-mono shadow-inner border border-white/5">
            <div class="flex items-center gap-2 text-violet-400 font-bold mb-1.5 uppercase tracking-widest text-[9px]">
              <span class="animate-pulse">🧠</span> 
              <span>Thinking Process</span>
            </div>
            <div class="opacity-80">${cleanInside}</div>
          </div>
        `;
      } else {
        let escaped = part
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;");
          
        const codeBlocks: string[] = [];
        escaped = escaped.replace(/```(.*?)\n([\s\S]*?)```/g, (match, lang, code) => {
          const id = codeBlocks.length;
          lang = lang.trim() || 'code';
          const trimmedCode = code.trim();
          
          const highlighted = highlightCode(trimmedCode, lang);
          const base64Code = btoa(encodeURIComponent(trimmedCode));
          
          const html = `
            <div class="code-container font-mono">
              <div class="code-header">
                <div class="flex items-center gap-2">
                  <div class="flex gap-1.5">
                    <span class="w-2.5 h-2.5 rounded-full bg-rose-500/80"></span>
                    <span class="w-2.5 h-2.5 rounded-full bg-amber-500/80"></span>
                    <span class="w-2.5 h-2.5 rounded-full bg-emerald-500/80"></span>
                  </div>
                  <span class="text-[9px] uppercase font-extrabold text-slate-500 tracking-wider ml-2">${lang}</span>
                </div>
                <button onclick="window.copyToClipboard(this)" data-code="${base64Code}" class="flex items-center gap-1.5 px-2.5 py-1 rounded bg-white/5 hover:bg-white/10 text-[10px] text-slate-400 hover:text-white transition-all shadow-sm cursor-pointer select-none">
                  <svg xmlns="http://www.w3.org/2000/svg" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" class="lucide lucide-copy"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
                  <span>Copy</span>
                </button>
              </div>
              <pre class="code-pre"><code>${highlighted}</code></pre>
            </div>
          `;
          codeBlocks.push(html);
          return `__CODE_BLOCK_${id}__`;
        });
        
        // Inline code blocks
        escaped = escaped.replace(/`([^`\n]+)`/g, '<code class="bg-[#14151b] border border-white/5 px-1.5 py-0.5 rounded text-violet-300 font-mono text-[11px]">$1</code>');
        
        // Typography matching markdown tags
        escaped = escaped.replace(/\*\*([^*]+)\*\*/g, '<strong class="font-bold text-white">$1</strong>');
        escaped = escaped.replace(/\*([^*]+)\*/g, '<em class="italic text-slate-300">$1</em>');

        escaped = escaped.replace(/^### (.*?)$/gm, '<h3 class="text-xs font-bold text-slate-200 mt-4 mb-1 uppercase tracking-wide">$1</h3>');
        escaped = escaped.replace(/^## (.*?)$/gm, '<h2 class="text-sm font-bold text-slate-100 mt-5 mb-2 border-b border-white/5 pb-1">$1</h2>');
        escaped = escaped.replace(/^# (.*?)$/gm, '<h1 class="text-base font-extrabold text-white mt-6 mb-3">$1</h1>');

        // Lists
        escaped = escaped.replace(/^\s*[-*]\s+(.*?)$/gm, '<li class="list-disc ml-5 my-1 text-slate-300">$1</li>');
        escaped = escaped.replace(/^\s*\d+\.\s+(.*?)$/gm, '<li class="list-decimal ml-5 my-1 text-slate-300">$1</li>');

        // Blockquotes
        escaped = escaped.replace(/^\s*>\s+(.*?)$/gm, '<blockquote class="border-l-2 border-violet-500 pl-3.5 py-0.5 my-2.5 text-slate-400 italic bg-violet-950/5 rounded-r">$1</blockquote>');

        // Restore placeholders
        codeBlocks.forEach((html, id) => {
          escaped = escaped.replace(`__CODE_BLOCK_${id}__`, html);
        });

        // Newline tags conversion
        escaped = escaped.replace(/\n/g, '<br/>');
        return escaped;
      }
    }).join("");
    
    return formatted;
  }

  // Radial positioning of nodes for dependency graph
  $: graphNodes = (() => {
    const { nodes } = dependencyGraph;
    if (!nodes || nodes.length === 0) return [];
    
    const cx = 160;
    const cy = 160;
    const r = 100;
    
    return nodes.map((n, idx) => {
      const angle = (idx / nodes.length) * 2 * Math.PI;
      return {
        ...n,
        x: cx + r * Math.cos(angle),
        y: cy + r * Math.sin(angle)
      };
    });
  })();

  // Resolve links for dependency SVG
  $: graphLinks = (() => {
    const { links } = dependencyGraph;
    if (!links || links.length === 0) return [];
    
    return links.map(link => {
      const sourceNode = graphNodes.find(n => n.id === link.source);
      const targetNode = graphNodes.find(n => n.id === link.target);
      if (sourceNode && targetNode) {
        return {
          sx: sourceNode.x,
          sy: sourceNode.y,
          tx: targetNode.x,
          ty: targetNode.y,
          source: link.source,
          target: link.target
        };
      }
      return null;
    }).filter(Boolean);
  })();
</script>

<main class="w-screen h-screen flex text-slate-100 overflow-hidden font-sans text-sm antialiased bg-transparent">
  
  <!-- COLUMN 1: SIDEBAR (320px) -->
  <aside class="w-[320px] border-r border-white/5 flex flex-col bg-[#0e1017]/70 backdrop-blur-xl select-none">
    
    <!-- Title / Index Action -->
    <div class="p-4 border-b border-white/5 flex items-center justify-between">
      <div class="flex items-center gap-2">
        <div class="p-1.5 rounded-lg bg-violet-600/20 border border-violet-500/25">
          <Bot class="text-violet-400 w-5 h-5" />
        </div>
        <div class="flex flex-col">
          <span class="font-extrabold text-white text-xs tracking-wider uppercase">{labels.appTitle}</span>
          <span class="text-[9px] text-slate-500 font-mono tracking-tight">{labels.appSubtitle}</span>
        </div>
      </div>
      <button on:click={runIndexer} title={labels.reindexCodebase} class="p-2 hover:bg-white/5 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer">
        <RefreshCw class="w-4 h-4" />
      </button>
    </div>

    <!-- Navigation Tabs Grid -->
    <div class="grid grid-cols-5 border-b border-white/5 bg-[#090a0f]/40 text-[10px] font-semibold text-center">
      <button on:click={() => activeTab = 'files'} class="py-3 flex flex-col items-center gap-1 border-b-2 transition-all duration-200 {activeTab === 'files' ? 'border-violet-500 text-violet-400 bg-white/5' : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-white/2'}">
        <Folder class="w-4 h-4" />
        <span>{labels.tabExplorer}</span>
      </button>
      <button on:click={() => activeTab = 'history'} class="py-3 flex flex-col items-center gap-1 border-b-2 transition-all duration-200 {activeTab === 'history' ? 'border-violet-500 text-violet-400 bg-white/5' : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-white/2'}">
        <History class="w-4 h-4" />
        <span>{labels.tabSessions}</span>
      </button>
      <button on:click={() => activeTab = 'agents'} class="py-3 flex flex-col items-center gap-1 border-b-2 transition-all duration-200 {activeTab === 'agents' ? 'border-violet-500 text-violet-400 bg-white/5' : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-white/2'}">
        <Bot class="w-4 h-4" />
        <span>{labels.tabCrew}</span>
      </button>
      <button on:click={() => activeTab = 'graph'} class="py-3 flex flex-col items-center gap-1 border-b-2 transition-all duration-200 {activeTab === 'graph' ? 'border-violet-500 text-violet-400 bg-white/5' : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-white/2'}">
        <Network class="w-4 h-4" />
        <span>{labels.tabGraph}</span>
      </button>
      <button on:click={() => activeTab = 'params'} class="py-3 flex flex-col items-center gap-1 border-b-2 transition-all duration-200 {activeTab === 'params' ? 'border-violet-500 text-violet-400 bg-white/5' : 'border-transparent text-slate-400 hover:text-slate-200 hover:bg-white/2'}">
        <Sliders class="w-4 h-4" />
        <span>{labels.tabParams}</span>
      </button>
    </div>

    <!-- Sidebar Views -->
    <div class="flex-1 overflow-y-auto p-3">
      
      <!-- File Tree Tab -->
      {#if activeTab === 'files'}
        <div in:fade={{ duration: 150 }} class="space-y-2.5 fade-in-slide">
          <div class="mb-3 flex flex-col gap-1.5 bg-[#090a0f]/50 border border-white/5 p-2.5 rounded-xl">
            <div class="flex items-center justify-between">
              <span class="text-[9px] font-bold text-slate-500 uppercase tracking-widest">{labels.activeWorkspace}</span>
              <button on:click={() => isEditingRoot = !isEditingRoot} class="text-[10px] text-violet-400 hover:text-violet-300 font-semibold cursor-pointer">
                {isEditingRoot ? "Cancel" : "Modify"}
              </button>
            </div>
            {#if isEditingRoot}
              <div in:slide={{ duration: 150 }} class="flex flex-col gap-1.5 mt-1.5">
                <input bind:value={projectRootInput} class="bg-black/40 border border-white/10 rounded-lg px-2.5 py-2 text-xs font-mono outline-none text-slate-200 focus:border-violet-500 focus:ring-1 focus:ring-violet-500/30" placeholder={labels.pathToWorkspace} />
                <button on:click={updateProjectRoot} class="w-full py-1.5 bg-violet-600 hover:bg-violet-500 text-white rounded-lg text-xs font-bold transition-all shadow-md">
                  Update Path
                </button>
              </div>
            {:else}
              <div class="text-[11px] text-slate-400 font-mono break-all bg-black/25 px-2.5 py-2 rounded-lg border border-white/5 flex items-center justify-between hover:border-white/10 transition-all cursor-default" title={projectRoot}>
                <span class="truncate pr-2">{projectRoot || labels.notSet}</span>
                <CheckCircle class="w-3.5 h-3.5 text-emerald-500 flex-shrink-0" />
              </div>
            {/if}
          </div>

          <!-- Global Staged Reviews Card -->
          {#if Object.keys(stagedFiles).length > 0}
            <div class="p-3 bg-emerald-950/20 border border-emerald-500/25 rounded-xl flex flex-col gap-2 shadow-inner" in:slide={{ duration: 150 }}>
              <div class="flex items-center gap-1.5 font-extrabold text-emerald-400 text-[10.5px] uppercase tracking-wider">
                <Sparkles class="w-3.5 h-3.5 text-emerald-400" />
                <span>{labels.stagedEdits} ({Object.keys(stagedFiles).length})</span>
              </div>
              <p class="text-[10px] text-slate-400 leading-normal">
                Autonomous agent crew proposed changes. Click files to review (highlighted in green).
              </p>
              <div class="flex gap-2 justify-end mt-1">
                <button on:click={() => rejectEdit()} class="px-2 py-1 hover:bg-rose-950/50 text-rose-400 border border-rose-900/30 rounded text-[9.5px] font-extrabold transition-all cursor-pointer">
                  Reject All
                </button>
                <button on:click={() => acceptEdit()} class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-500 text-white rounded text-[9.5px] font-extrabold transition-all cursor-pointer shadow-md">
                  Accept All
                </button>
              </div>
            </div>
          {/if}

          <div class="space-y-1">
            {#each fileTree as node}
              {#if node.type === 'directory'}
                <div class="pl-1">
                  <div class="flex items-center gap-2 py-1.5 px-2 text-slate-300 hover:bg-white/5 rounded-lg cursor-pointer transition-all">
                    <Folder class="w-4 h-4 text-violet-400" />
                    <span class="font-semibold text-xs">{node.name}</span>
                  </div>
                  {#if node.children}
                    <div class="pl-3 border-l border-white/5 ml-3.5 space-y-1 mt-1">
                      {#each node.children as subnode}
                        <button on:click={() => openFile(subnode.path)} class="flex items-center gap-2 py-1 px-2.5 rounded-lg text-left w-full text-xs transition-all {selectedFile === subnode.path ? 'bg-violet-500/10 text-white border-l-2 border-violet-500 pl-2 rounded-l-none' : (stagedFiles[subnode.path] ? 'text-emerald-400 bg-emerald-950/20 font-bold border-l-2 border-emerald-500 rounded-l-none pl-2' : 'text-slate-400 hover:text-white hover:bg-white/5')}">
                          <FileCode class="w-3.5 h-3.5 {stagedFiles[subnode.path] ? 'text-emerald-400' : 'text-slate-500'}" />
                          <span class="truncate">{subnode.name}</span>
                        </button>
                      {/each}
                    </div>
                  {/if}
                </div>
              {:else}
                <button on:click={() => openFile(node.path)} class="flex items-center gap-2 py-1.5 px-3 rounded-lg w-full text-left text-xs transition-all {selectedFile === node.path ? 'bg-violet-500/10 text-white border-l-2 border-violet-500 pl-2 rounded-l-none' : (stagedFiles[node.path] ? 'text-emerald-400 bg-emerald-950/20 font-bold border-l-2 border-emerald-500 rounded-l-none pl-2' : 'text-slate-300 hover:text-white hover:bg-white/5')}">
                  <FileText class="w-4 h-4 {stagedFiles[node.path] ? 'text-emerald-400' : 'text-slate-500'}" />
                  <span class="truncate">{node.name}</span>
                </button>
              {/if}
            {/each}
          </div>
        </div>

      <!-- History Tab -->
      {:else if activeTab === 'history'}
        <div in:fade={{ duration: 150 }} class="space-y-3 fade-in-slide">
          <div class="flex gap-2 p-0.5">
            <input bind:value={sessionNameInput} placeholder={labels.newSessionPlaceholder} class="flex-1 bg-black/30 border border-white/5 rounded-lg px-2.5 py-2 text-xs outline-none focus:border-violet-500 text-slate-200" />
            <button on:click={createSession} class="p-2.5 bg-violet-600 hover:bg-violet-500 text-white rounded-lg transition-all active:scale-95 shadow-md shadow-violet-500/10" title={labels.spawnSession}>
              <Plus class="w-4 h-4" />
            </button>
          </div>
          <div class="space-y-2">
            {#each sessions as s}
              <div class="group flex items-center justify-between p-3 rounded-xl border transition-all cursor-pointer {s.id === currentSessionId ? 'bg-violet-950/20 border-violet-500/30 text-white' : 'bg-[#121420]/30 border-white/5 hover:border-violet-500/20 text-slate-300 hover:bg-[#121420]/50'}">
                <div on:click={() => selectSession(s.id)} class="flex-1 truncate pr-2">
                  <div class="font-bold text-xs truncate transition-all {s.id === currentSessionId ? 'text-violet-400' : 'group-hover:text-slate-100'}">{s.name}</div>
                  <div class="text-[9px] text-slate-500 mt-1 font-mono">{new Date(s.updated_at).toLocaleDateString()} &bull; {new Date(s.updated_at).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}</div>
                </div>
                <button on:click={() => deleteSession(s.id)} class="p-1.5 rounded-lg opacity-0 group-hover:opacity-100 hover:bg-rose-950/30 hover:text-rose-400 text-slate-500 transition-all cursor-pointer">
                  <Trash2 class="w-3.5 h-3.5" />
                </button>
              </div>
            {/each}
          </div>
        </div>

      <!-- Crew Members -->
      {:else if activeTab === 'agents'}
        <div in:fade={{ duration: 150 }} class="space-y-3 fade-in-slide">
          <div class="flex items-center justify-between px-1">
            <span class="text-[9px] font-bold text-slate-500 uppercase tracking-widest">{labels.activeCrewMembers}</span>
            <span class="text-[9px] px-1.5 py-0.5 rounded bg-violet-600/10 text-violet-400 font-bold border border-violet-500/10">{labels.agentsCount}</span>
          </div>
          <div class="space-y-2.5">
            {#each AGENTS_LIST as agent}
              {@const theme = getAgentTheme(agent.name)}
              <div class="p-3 border rounded-xl flex flex-col gap-1.5 transition-all duration-300 {activeAgent === agent.name ? 'agent-active shadow-lg' : 'bg-[#121420]/30 border-white/5 hover:border-white/10'}">
                <div class="flex items-center justify-between">
                  <span class="font-bold text-xs transition-colors {activeAgent === agent.name ? 'text-violet-400' : 'text-slate-200'}">{agent.name}</span>
                  <span class="text-[8px] px-2 py-0.5 rounded-full bg-white/5 border border-white/5 text-slate-400 font-mono">{agent.role}</span>
                </div>
                <p class="text-[10.5px] text-slate-400 leading-relaxed">{agent.desc}</p>
              </div>
            {/each}
          </div>
        </div>

      <!-- Graph -->
      {:else if activeTab === 'graph'}
        <div in:fade={{ duration: 150 }} class="flex flex-col items-center fade-in-slide space-y-3">
          <div class="w-full flex items-center justify-between px-1 mb-1">
            <span class="text-[9px] font-bold text-slate-500 uppercase tracking-widest">{labels.importsSchema}</span>
            <span class="text-[9px] text-slate-500 font-mono">{labels.interactive}</span>
          </div>
          
          {#if graphNodes.length === 0}
            <div class="w-full p-8 border border-dashed border-white/5 rounded-xl text-center text-xs text-slate-500 bg-[#121420]/20">
              No index mapping discovered.
            </div>
          {:else}
            <div class="relative w-full aspect-square bg-[#0d0e12]/60 rounded-2xl border border-white/5 overflow-hidden shadow-inner flex items-center justify-center">
              <svg class="w-full h-full" viewBox="0 0 320 320">
                <defs>
                  <filter id="glow" x="-20%" y="-20%" width="140%" height="140%">
                    <feGaussianBlur stdDeviation="3" result="blur" />
                    <feComposite in="SourceGraphic" in2="blur" operator="over" />
                  </filter>
                  <marker id="arrow" viewBox="0 0 10 10" refX="16" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                    <path d="M 0 0 L 10 5 L 0 10 z" fill="#8b5cf6" />
                  </marker>
                </defs>

                <!-- Dependency Links -->
                {#each graphLinks as link}
                  {#if link}
                    {@const highlight = hoverNode === link.source || hoverNode === link.target}
                    <path d="M {link.sx} {link.sy} L {link.tx} {link.ty}" 
                          stroke={highlight ? '#a78bfa' : '#2d3142'} 
                          stroke-width={highlight ? 2 : 0.8}
                          opacity={highlight ? 1 : 0.5}
                          marker-end="url(#arrow)"
                          fill="none"
                          transition:fade />
                  {/if}
                {/each}

                <!-- File Nodes -->
                {#each graphNodes as node}
                  <g on:mouseenter={() => hoverNode = node.id}
                     on:mouseleave={() => hoverNode = null}
                     class="cursor-pointer">
                    <circle cx={node.x} cy={node.y} r={hoverNode === node.id ? 8 : 6} 
                            fill={hoverNode === node.id ? '#a78bfa' : '#6d28d9'} 
                            stroke="#ffffff" stroke-width="1.5"
                            filter={hoverNode === node.id ? 'url(#glow)' : ''}
                            transition:fade />
                    
                    <text x={node.x} y={node.y - 12} 
                          text-anchor="middle" 
                          fill={hoverNode === node.id ? '#ffffff' : '#94a3b8'} 
                          font-size="8" 
                          font-family="monospace"
                          class="pointer-events-none font-bold">
                      {node.label}
                    </text>
                  </g>
                {/each}
              </svg>
            </div>
            <p class="text-[10px] text-slate-500 text-center font-mono">
              Hover nodes to analyze file relationships
            </p>
          {/if}
        </div>

      <!-- Settings / Parameters Drawer (llama.cpp style!) -->
      {:else if activeTab === 'params'}
        <div in:fade={{ duration: 150 }} class="space-y-4 fade-in-slide">
          <div class="px-1">
            <span class="text-[9px] font-bold text-slate-500 uppercase tracking-widest">{labels.generationConfig}</span>
          </div>

          <!-- Temp Slider -->
          <div class="flex flex-col gap-1.5 p-3 rounded-xl bg-[#121420]/30 border border-white/5">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">{labels.temperature}</span>
              <span class="text-violet-400 font-mono font-bold">{temperature}</span>
            </div>
            <input type="range" min="0.0" max="1.5" step="0.05" bind:value={temperature} />
            <span class="text-[9.5px] text-slate-500">{labels.temperatureDesc}</span>
          </div>

          <!-- Top P Slider -->
          <div class="flex flex-col gap-1.5 p-3 rounded-xl bg-[#121420]/30 border border-white/5">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">{labels.topP}</span>
              <span class="text-violet-400 font-mono font-bold">{topP}</span>
            </div>
            <input type="range" min="0.0" max="1.0" step="0.05" bind:value={topP} />
            <span class="text-[9.5px] text-slate-500">{labels.topPDesc}</span>
          </div>

          <!-- Repeat Penalty Slider -->
          <div class="flex flex-col gap-1.5 p-3 rounded-xl bg-[#121420]/30 border border-white/5">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">{labels.repeatPenalty}</span>
              <span class="text-violet-400 font-mono font-bold">{repeatPenalty}</span>
            </div>
            <input type="range" min="1.0" max="1.5" step="0.05" bind:value={repeatPenalty} />
            <span class="text-[9.5px] text-slate-500">{labels.repeatPenaltyDesc}</span>
          </div>

          <!-- Max Tokens -->
          <div class="flex flex-col gap-1.5 p-3 rounded-xl bg-[#121420]/30 border border-white/5">
            <div class="flex justify-between items-center text-xs">
              <span class="text-slate-300 font-semibold">{labels.maxTokensLabel}</span>
              <span class="text-violet-400 font-mono font-bold">{maxTokens}</span>
            </div>
            <input type="range" min="256" max="8192" step="256" bind:value={maxTokens} />
            <span class="text-[9.5px] text-slate-500">{labels.maxTokensDesc}</span>
          </div>

          <!-- Seed -->
          <div class="flex flex-col gap-1.5 p-3 rounded-xl bg-[#121420]/30 border border-white/5">
            <label class="text-xs text-slate-300 font-semibold">{labels.randomSeed}</label>
            <input type="number" bind:value={seed} class="bg-black/30 border border-white/5 rounded-lg px-2 py-1 text-xs outline-none text-slate-200 text-center font-mono focus:border-violet-500" />
            <span class="text-[9.5px] text-slate-500">{labels.randomSeedDesc}</span>
          </div>

          <!-- System Message -->
          <div class="flex flex-col gap-1.5 p-3 rounded-xl bg-[#121420]/30 border border-white/5">
            <label class="text-xs text-slate-300 font-semibold">{labels.systemPrompt}</label>
            <textarea bind:value={systemPrompt} rows="3" class="bg-black/30 border border-white/5 rounded-lg p-2 text-xs outline-none text-slate-300 focus:border-violet-500 resize-none"></textarea>
          </div>
        </div>
      {/if}
    </div>
  </aside>

  <!-- COLUMN 2: CHAT & TASK STREAM (Flex-grow) -->
  <section class="flex-1 flex flex-col bg-[#07080d]/30 overflow-hidden relative">
    
    <!-- Llama.cpp style Dashboard Header -->
    <div class="px-6 py-3 bg-gradient-animate border-b border-white/5 flex items-center justify-between shadow-lg relative z-10">
      <div class="flex items-center gap-4">
        
        <!-- Pulse connection badge -->
        <div class="flex items-center gap-2">
          <div class="relative flex h-2 w-2">
            {#if isStreaming || activeAgent !== 'Idle'}
              <span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              <span class="relative inline-flex rounded-full h-2 w-2 bg-emerald-500 pulse-green"></span>
            {:else}
              <span class="relative inline-flex rounded-full h-2 w-2 bg-slate-500"></span>
            {/if}
          </div>
          <span class="text-[10px] text-slate-500 uppercase tracking-widest font-bold">{labels.inferenceLive}</span>
        </div>

        <div class="h-4 w-px bg-white/5"></div>

        <!-- Speaker badge -->
        <div>
          <span class="text-xs text-slate-300">{labels.activeAgent}</span>
          <span class="text-xs font-bold border rounded px-1.5 py-0.5 font-mono shadow-sm transition-all duration-300 {activeAgentTheme.badge} {activeAgentTheme.border}">
            {activeAgent}
          </span>
          <span class="text-[11px] text-slate-500 ml-2 font-medium italic">{activeAgentStatus}</span>
        </div>
      </div>

      <!-- LLM Stats Cards (llama.cpp aesthetic) -->
      <div class="flex items-center gap-3">
        <div class="flex gap-2">
          <!-- Model name -->
          <div class="flex items-center gap-1.5 px-2.5 py-1 bg-[#121420]/60 border border-white/5 rounded-lg text-[10px] text-slate-300 font-mono shadow-sm">
            <Cpu class="w-3.5 h-3.5 text-violet-400" />
            <span>{llmModelName}</span>
          </div>

          <!-- Speed -->
          {#if currentSpeed > 0}
            <div in:fade class="flex items-center gap-1.5 px-2.5 py-1 bg-[#121420]/60 border border-violet-500/20 rounded-lg text-[10px] text-violet-400 font-mono shadow-sm font-semibold animate-pulse">
              <Activity class="w-3.5 h-3.5" />
              <span>{currentSpeed} t/s</span>
            </div>
          {/if}

          <!-- Context usage -->
          <div class="flex items-center gap-1.5 px-2.5 py-1 bg-[#121420]/60 border border-white/5 rounded-lg text-[10px] text-slate-400 font-mono shadow-sm">
            <span>{labels.ctx8k}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Chat Message Log -->
    <div id="chat-container" class="flex-1 overflow-y-auto p-6 space-y-6">
      {#if messages.length === 0}
        <div class="h-full flex flex-col items-center justify-center text-center p-8 select-none">
          <div class="p-5 rounded-full bg-violet-600/10 border border-violet-500/10 shadow-xl mb-4 text-violet-400/80">
            <Sparkles class="w-10 h-10 animate-pulse" />
          </div>
          <h2 class="text-sm font-bold text-slate-200">{labels.initSession}</h2>
          <p class="text-xs text-slate-500 max-w-sm mt-1.5 leading-relaxed">
            Configure your parameters or load file contexts in the sidebar explorer, then write a query below to start the crew orchestration.
          </p>
        </div>
      {/if}

      {#each messages as m (m.timestamp + m.sender + m.content.length)}
        {@const isUser = m.sender === 'UserProxy'}
        {@const agentTheme = getAgentTheme(m.sender)}
        
        <div in:fly={{ y: 15, duration: 350 }} class="flex gap-4.5 {isUser ? 'justify-end' : 'justify-start'}">
          
          <!-- Avatar Icon -->
          {#if !isUser}
            <div class="w-9 h-9 rounded-xl border flex items-center justify-center font-bold text-xs shadow-md transition-transform hover:scale-105 {agentTheme.bg} {agentTheme.border} {agentTheme.text}">
              {m.sender[0]}
            </div>
          {/if}
          
          <div class="max-w-[78%] flex flex-col gap-1.5">
            <!-- Header Label -->
            <div class="text-[10px] text-slate-500 flex items-center gap-2 px-1">
              <span class="font-extrabold text-slate-300 tracking-wide">{m.sender}</span>
              {#if m.recipient}
                <div class="flex items-center gap-1">
                  <ChevronRight class="w-3 h-3 text-slate-600" />
                  <span class="font-semibold text-slate-400">{m.recipient}</span>
                </div>
              {/if}
              <span class="text-[9px] font-mono text-slate-600">&bull; {new Date(m.timestamp).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit', second: '2-digit'})}</span>
            </div>
            
            <!-- Message Bubble glass card style -->
            <div class="p-4.5 rounded-2xl leading-relaxed text-[12.5px] break-words shadow-md border transition-all duration-300 hover:shadow-xl {isUser ? 'bg-gradient-to-br from-violet-600/90 to-indigo-700/90 text-white border-violet-500/20 rounded-tr-none shadow-violet-500/5' : 'bg-[#0f111a]/70 backdrop-blur-md border-white/5 text-slate-200 rounded-tl-none'} {m.streaming ? 'border-violet-500/30 ring-1 ring-violet-500/10' : ''}">
              {@html formatMarkdown(m.content)}{#if m.streaming}<span class="inline-block w-1.5 h-3.5 bg-violet-400 ml-1 streaming-cursor align-middle rounded-full"></span>{/if}

              <!-- Tool Invocation logs inside bubbles -->
              {#if m.tool_calls}
                <div class="mt-4 space-y-2 border-t border-white/5 pt-3.5">
                  {#each m.tool_calls as tc}
                    <div class="px-3.5 py-2.5 rounded-xl bg-black/45 border border-white/5 text-[11px] font-mono text-amber-400/90 flex items-center justify-between shadow-inner">
                      <div class="flex items-center gap-2">
                        <span class="animate-pulse flex h-1.5 w-1.5 rounded-full bg-amber-400"></span>
                        <span>Exec: <strong class="text-white">{tc.function?.name || 'unknown'}</strong></span>
                      </div>
                      <span class="text-[9px] text-slate-500 uppercase tracking-widest font-bold">Invoked</span>
                    </div>
                  {/each}
                </div>
              {/if}
            </div>
          </div>

          <!-- User Avatar Icon -->
          {#if isUser}
            <div class="w-9 h-9 rounded-xl border flex items-center justify-center font-bold text-xs shadow-md transition-transform hover:scale-105 {agentTheme.bg} {agentTheme.border} {agentTheme.text}">
              U
            </div>
          {/if}
        </div>
      {/each}
    </div>

    <!-- Collapsible Live Tools console drawer -->
    {#if toolLogs.length > 0}
      <div class="mx-6 mb-3 border border-white/5 rounded-xl overflow-hidden bg-[#0d0e15]/90 backdrop-blur-md shadow-lg transition-all duration-300">
        <details class="text-xs">
          <summary class="px-4 py-3 cursor-pointer font-bold text-slate-300 hover:text-white flex items-center justify-between bg-black/20 select-none outline-none">
            <div class="flex items-center gap-2">
              <Terminal class="w-3.5 h-3.5 text-violet-400" />
              <span>{labels.toolCallLogs} <span class="px-1.5 py-0.5 rounded-full bg-white/5 font-bold font-mono ml-1 text-slate-400">{toolLogs.length}</span></span>
            </div>
            <span class="text-[9px] text-slate-500 font-mono tracking-wider uppercase">{labels.clickToExpand}</span>
          </summary>
          <div class="p-3 max-h-[140px] overflow-y-auto space-y-2 font-mono text-[10.5px] bg-black/40 border-t border-white/5">
            {#each toolLogs as log}
              <div class="p-2 border-b border-white/5 flex flex-col gap-1 rounded hover:bg-white/1">
                <div class="flex justify-between items-center text-slate-500 text-[9px]">
                  <span>[{new Date(log.timestamp).toLocaleTimeString()}]</span>
                  <span class={log.type === 'call' ? 'text-amber-400 font-bold' : 'text-emerald-400 font-bold'}>{log.type.toUpperCase()}</span>
                </div>
                <div>
                  <span class="text-slate-300 font-bold">{log.name}</span>
                  {#if log.type === 'call'}
                    <span class="text-slate-400 text-[10px] ml-2 block truncate">Args: {JSON.stringify(log.args)}</span>
                  {:else}
                    <span class="text-slate-400 text-[10px] ml-2 block truncate">Result: {log.result}</span>
                  {/if}
                </div>
              </div>
            {/each}
          </div>
        </details>
      </div>
    {/if}

    <!-- Input text box & upload actions -->
    <div class="p-6 border-t border-white/5 bg-[#0e1017]/70 backdrop-blur-xl flex flex-col gap-3 shadow-2xl z-10">
      
      <!-- Upload image block indicator -->
      {#if uploadImageBase64}
        <div in:slide={{ duration: 150 }} class="flex items-center justify-between bg-black/40 border border-white/5 p-2 px-4 rounded-xl shadow-inner">
          <div class="flex items-center gap-2.5">
            <Image class="text-violet-400 w-4 h-4" />
            <span class="text-xs truncate text-slate-300 max-w-[250px] font-mono">{uploadFileName}</span>
          </div>
          <button on:click={() => { uploadImageBase64 = ''; uploadFileName = ''; }} class="text-xs text-rose-400 hover:text-rose-300 hover:underline cursor-pointer select-none font-bold">
            Cancel
          </button>
        </div>
      {/if}

      <div class="flex gap-3 items-end">
        <!-- Hidden input selector -->
        <input type="file" accept="image/*" bind:this={imageInput} on:change={handleImageUpload} class="hidden" />
        
        <button on:click={() => imageInput.click()} class="p-3 bg-white/5 hover:bg-white/10 border border-white/5 rounded-xl text-slate-400 hover:text-white transition-all shadow-sm active:scale-95 cursor-pointer" title="Attach screenshot payload (OCR / UI specs)">
          <Image class="w-4.5 h-4.5" />
        </button>

        <textarea bind:value={promptText} placeholder={labels.taskPlaceholder} 
                  class="flex-1 bg-black/40 border border-white/5 rounded-xl px-4 py-3 text-xs outline-none focus:ring-1 focus:ring-violet-500/30 focus:border-violet-500 transition-all resize-none min-h-[46px] max-h-[120px] text-slate-200 font-sans"
                  on:keydown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); startTask(); } }}></textarea>
        
        {#if isTaskRunning}
          <button on:click={cancelTask} class="px-5 py-3 bg-rose-600 hover:bg-rose-500 text-white rounded-xl font-bold flex items-center gap-2 shadow-lg shadow-rose-600/20 transition-all hover:scale-[1.02] active:scale-[0.98] cursor-pointer">
            <X class="w-4 h-4 text-white" />
            <span>{labels.stopCrew}</span>
          </button>
        {:else}
          <button on:click={startTask} class="px-5 py-3 bg-violet-600 hover:bg-violet-500 text-white rounded-xl font-bold flex items-center gap-2 shadow-lg shadow-violet-600/20 transition-all hover:scale-[1.02] active:scale-[0.98] cursor-pointer">
            <Play class="w-4 h-4 fill-current text-white" />
            <span>{labels.executeCrew}</span>
          </button>
        {/if}
      </div>
    </div>
  </section>

  <!-- COLUMN 3: MONACO EDITOR (45vw) -->
  <section class="w-[45vw] flex flex-col bg-[#08090d]/80 border-l border-white/5 backdrop-blur-md">
    
    <!-- Editor Device Shell -->
    <div class="flex-1 p-4 bg-black/10 flex flex-col h-full">
      {#if selectedFile}
        <div class="flex-1 rounded-2xl overflow-hidden border border-white/5 shadow-2xl relative bg-[#0d0e12] flex flex-col h-full">
          
          <!-- Window Chrome Title bar -->
          <div class="h-11 bg-slate-950/70 border-b border-white/5 flex items-center px-4 justify-between select-none">
            <div class="flex items-center gap-2">
              <div class="flex gap-1.5">
                <span class="w-2.5 h-2.5 rounded-full bg-rose-500/80"></span>
                <span class="w-2.5 h-2.5 rounded-full bg-amber-500/80"></span>
                <span class="w-2.5 h-2.5 rounded-full bg-emerald-500/80"></span>
              </div>
              <div class="h-3 w-px bg-white/10 ml-1.5"></div>
              <span class="text-xs text-slate-400 font-mono ml-2 truncate max-w-[280px]" title={selectedFile}>{selectedFile}</span>
            </div>
            
            <button on:click={() => saveFile(selectedContent)} class="px-3.5 py-1.5 bg-violet-600 hover:bg-violet-500 text-white text-[11px] font-bold rounded-lg flex items-center gap-1.5 transition-all shadow-md shadow-violet-500/10 cursor-pointer active:scale-95">
              <Save class="w-3.5 h-3.5" />
              <span>{labels.saveFile}</span>
            </button>
          </div>

          <!-- Staged Edit Toolbar -->
          {#if stagedFiles[selectedFile]}
            <div class="px-4 py-2 bg-emerald-950/30 border-b border-emerald-500/25 flex items-center justify-between text-xs select-none flex-shrink-0" in:slide={{ duration: 150 }}>
              <div class="flex items-center gap-2">
                <span class="relative flex h-2 w-2">
                  <span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                  <span class="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                </span>
                <span class="text-emerald-400 font-extrabold tracking-wider uppercase text-[10px]">{labels.stagedChangesReview}</span>
                <span class="text-slate-500 font-mono">({stagedFiles[selectedFile].original === "" ? labels.newFile : labels.overwrittenFile})</span>
              </div>
              <div class="flex gap-2">
                <button on:click={() => rejectEdit(selectedFile)} class="px-2.5 py-1.5 bg-rose-600 hover:bg-rose-500 active:scale-95 text-white text-[10px] font-extrabold rounded-md shadow-lg shadow-rose-500/10 cursor-pointer transition-all">
                  Reject
                </button>
                <button on:click={() => acceptEdit(selectedFile)} class="px-2.5 py-1.5 bg-emerald-600 hover:bg-emerald-500 active:scale-95 text-white text-[10px] font-extrabold rounded-md shadow-lg shadow-emerald-500/10 cursor-pointer transition-all">
                  Accept
                </button>
              </div>
            </div>
          {/if}

          <!-- Monaco Editor Frame -->
          <div class="flex-1 relative">
            <MonacoEditor bind:value={selectedContent} filepath={selectedFile} onSave={saveFile} originalContent={stagedFiles[selectedFile] ? stagedFiles[selectedFile].original : null} />
          </div>
        </div>
      {:else}
        <div class="w-full h-full flex flex-col items-center justify-center text-slate-500 gap-4 select-none border border-dashed border-white/5 rounded-2xl bg-[#090a0f]/40 shadow-inner">
          <div class="p-5 bg-[#121420]/30 rounded-full border border-white/5 shadow-lg text-violet-400/60">
            <FileCode class="w-10 h-10" />
          </div>
          <div class="text-center">
            <span class="text-xs text-slate-400 font-semibold tracking-wide block">{labels.noActiveFile}</span>
            <span class="text-[10px] text-slate-600 mt-1 block">{labels.doubleClickToEdit}</span>
          </div>
        </div>
      {/if}
    </div>

    <!-- Resizable Sandbox Terminal Drawer (adjustable height) -->
    <div class="border-t border-white/5 bg-[#0e1017]/90 text-xs flex flex-col transition-[height] duration-75 relative" style="height: {isTerminalOpen ? terminalHeight + 'px' : '40px'}">
      
      <!-- Resize Handle Bar -->
      {#if isTerminalOpen}
        <div on:mousedown={startResize} class="absolute -top-1 left-0 right-0 h-2 bg-transparent hover:bg-violet-500/60 cursor-ns-resize transition-all z-20" title="Drag to resize console"></div>
      {/if}

      <!-- Terminal Header -->
      <div class="px-5 h-10 flex items-center justify-between bg-black/20 select-none flex-shrink-0 border-b border-white/5">
        <button on:click={() => isTerminalOpen = !isTerminalOpen} class="flex items-center gap-2 font-bold text-slate-300 hover:text-white outline-none cursor-pointer">
          <Terminal class="w-3.5 h-3.5 text-violet-400" />
          <span>{labels.sandboxConsole}</span>
        </button>
        <div class="flex items-center gap-3">
          <span class="text-[9px] text-slate-500 font-mono uppercase tracking-wider">
            {isTerminalOpen ? labels.dragToResize : labels.collapsed}
          </span>
          <button on:click={() => isTerminalOpen = !isTerminalOpen} class="text-slate-400 hover:text-white transition-all cursor-pointer font-bold">
            {#if isTerminalOpen}
              <span class="text-[10px] bg-white/5 px-2 py-0.5 rounded border border-white/5">{labels.btnHide}</span>
            {:else}
              <span class="text-[10px] bg-violet-600 text-white px-2 py-0.5 rounded border border-violet-500/30">{labels.btnShow}</span>
            {/if}
          </button>
        </div>
      </div>
      
      <!-- Terminal Content -->
      {#if isTerminalOpen}
        <div class="p-4 flex-1 flex flex-col gap-3 min-h-0 bg-black/30 overflow-hidden" in:fade={{ duration: 100 }}>
          <div class="flex gap-2 flex-shrink-0">
            <input bind:value={terminalCommand} 
                   placeholder={labels.terminalPlaceholder} 
                   class="flex-1 bg-black/40 border border-white/5 rounded-lg px-3 py-2 text-xs text-emerald-400 font-mono outline-none focus:border-violet-500" 
                   on:keydown={(e) => { if (e.key === 'Enter') runTerminalCommand(); }} />
            <button on:click={runTerminalCommand} 
                    disabled={runningTerminal} 
                    class="px-4.5 bg-violet-600 hover:bg-violet-500 disabled:bg-violet-850 disabled:text-slate-400 text-white text-xs font-bold rounded-lg transition-all shadow-md shadow-violet-500/10 cursor-pointer active:scale-95">
              {runningTerminal ? labels.btnRunning : labels.btnExecute}
            </button>
          </div>
          <pre class="bg-black/50 p-3.5 rounded-xl border border-white/5 text-[10.5px] font-mono text-slate-300 flex-1 overflow-y-auto shadow-inner min-h-0 whitespace-pre-wrap">{terminalOutput || labels.consoleWaiting}</pre>
        </div>
      {/if}
    </div>
  </section>
</main>
