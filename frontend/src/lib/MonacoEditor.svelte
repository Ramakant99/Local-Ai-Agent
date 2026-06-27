<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import loader from '@monaco-editor/loader';

  export let value: string = '';
  export let language: string = 'typescript'; // Kept for interface compatibility
  export let filepath: string = '';
  export let onSave: (val: string) => void = () => {};
  export let originalContent: string | null = null;

  let container: HTMLDivElement;
  let editor: any = null;
  let monaco: any = null;
  let originalModel: any = null;
  let modifiedModel: any = null;
  let model: any = null;

  let isDiffMode = false;

  // React to originalContent and determine diff mode
  $: {
    const nextDiffMode = (originalContent !== null);
    if (monaco && container && (nextDiffMode !== isDiffMode || !editor)) {
      isDiffMode = nextDiffMode;
      recreateEditor();
    }
  }

  // Reactively update value if it changes from outside
  $: if (monaco && editor) {
    if (isDiffMode && modifiedModel) {
      if (modifiedModel.getValue() !== value) {
        modifiedModel.setValue(value);
      }
    } else if (!isDiffMode && model) {
      if (model.getValue() !== value) {
        model.setValue(value);
      }
    }
  }

  // Update editor file model when filepath changes
  $: if (monaco && editor && filepath) {
    recreateEditor();
  }

  function getLanguageFromExtension(ext: string) {
    let lang = 'plaintext';
    if (ext === 'py') lang = 'python';
    else if (ext === 'js' || ext === 'jsx') lang = 'javascript';
    else if (ext === 'ts' || ext === 'tsx') lang = 'typescript';
    else if (ext === 'svelte') lang = 'html';
    else if (ext === 'json') lang = 'json';
    else if (ext === 'md') lang = 'markdown';
    else if (ext === 'html') lang = 'html';
    else if (ext === 'css') lang = 'css';
    else if (['cpp', 'cc', 'cxx', 'hpp', 'h'].includes(ext)) lang = 'cpp';
    else if (ext === 'c') lang = 'c';
    else if (ext === 'rs') lang = 'rust';
    else if (ext === 'go') lang = 'go';
    else if (ext === 'sql') lang = 'sql';
    else if (ext === 'xml') lang = 'xml';
    else if (['yaml', 'yml'].includes(ext)) lang = 'yaml';
    else if (['sh', 'bash', 'zsh'].includes(ext)) lang = 'shell';
    else if (ext === 'dockerfile') lang = 'dockerfile';
    return lang;
  }

  function recreateEditor() {
    // 1. Dispose existing editor and models
    if (editor) {
      editor.dispose();
      editor = null;
    }
    if (originalModel) {
      originalModel.dispose();
      originalModel = null;
    }
    if (modifiedModel) {
      modifiedModel.dispose();
      modifiedModel = null;
    }
    if (model) {
      model.dispose();
      model = null;
    }
    
    // Clear container children
    container.innerHTML = '';
    
    // 2. Create the appropriate editor
    const ext = (filepath.split('.').pop() || '').toLowerCase();
    const lang = getLanguageFromExtension(ext);
    
    const commonOptions = {
      theme: 'vs-dark',
      automaticLayout: true,
      minimap: { enabled: false },
      fontSize: 14,
      tabSize: 4,
      fontFamily: 'JetBrains Mono, Fira Code, Consolas, monospace',
    };

    if (isDiffMode) {
      const diffEditor = monaco.editor.createDiffEditor(container, {
        ...commonOptions,
        renderSideBySide: false, // Inline diff is much cleaner in a 45vw pane
        readOnly: false,
        originalEditable: false
      });
      
      originalModel = monaco.editor.createModel(originalContent || '', lang);
      modifiedModel = monaco.editor.createModel(value || '', lang);
      
      diffEditor.setModel({
        original: originalModel,
        modified: modifiedModel
      });
      
      editor = diffEditor;
      
      // Listen to changes in the modified side of the diff editor
      const modifiedEditor = diffEditor.getModifiedEditor();
      modifiedEditor.onDidChangeModelContent(() => {
        value = modifiedEditor.getValue();
      });
      
      modifiedEditor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
        onSave(modifiedEditor.getValue());
      });
    } else {
      const normalEditor = monaco.editor.create(container, {
        ...commonOptions,
        glyphMargin: true
      });
      
      const uri = monaco.Uri.file(filepath || 'untitled');
      let existingModel = monaco.editor.getModel(uri);
      
      if (existingModel) {
        if (existingModel.getValue() !== value) {
          existingModel.setValue(value);
        }
        model = existingModel;
      } else {
        model = monaco.editor.createModel(value, lang, uri);
      }
      
      normalEditor.setModel(model);
      editor = normalEditor;
      
      normalEditor.onDidChangeModelContent(() => {
        value = normalEditor.getValue();
      });
      
      normalEditor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
        onSave(normalEditor.getValue());
      });
    }
  }

  onMount(async () => {
    try {
      loader.config({ paths: { vs: 'https://cdnjs.cloudflare.com/ajax/libs/monaco-editor/0.45.0/min/vs' } });
      monaco = await loader.init();
      recreateEditor();
    } catch (e) {
      console.error('Error loading Monaco Editor:', e);
    }
  });

  onDestroy(() => {
    if (editor) {
      editor.dispose();
    }
    if (originalModel) {
      originalModel.dispose();
    }
    if (modifiedModel) {
      modifiedModel.dispose();
    }
    if (model) {
      model.dispose();
    }
  });
</script>

<div bind:this={container} class="w-full h-full border border-darkbg-700 rounded-md overflow-hidden bg-[#1e1e1e]"></div>
