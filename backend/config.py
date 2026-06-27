import os

def load_dotenv(dotenv_path=None):
    """Simple parser to load a .env file into environment variables without external library dependencies."""
    if dotenv_path is None:
        # Default path: project root directory (one level up from backend)
        dotenv_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if os.path.exists(dotenv_path):
        try:
            with open(dotenv_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    # Skip empty lines and comments
                    if not line or line.startswith('#'):
                        continue
                    parts = line.split('=', 1)
                    if len(parts) == 2:
                        key = parts[0].strip()
                        val = parts[1].strip()
                        # Clean quotes around value
                        if val.startswith(('"', "'")) and val.endswith(('"', "'")):
                            val = val[1:-1]
                        if key not in os.environ:
                            os.environ[key] = val
        except Exception as e:
            print(f"Error loading .env file: {e}")

# Load variables
load_dotenv()

# Configuration variables with fallback defaults
LLM_MODEL = os.environ.get("LLM_MODEL", "gemma-4-12b-it-Q4_K_M.gguf")
LLM_API_BASE = os.environ.get("LLM_API_BASE", "http://localhost:8082/v1")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "not-needed")

EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "gemma-4-12b-it-Q4_K_M.gguf")
EMBEDDING_URL = os.environ.get("EMBEDDING_URL", "http://localhost:8082/v1/embeddings")
EMBEDDING_DIM = int(os.environ.get("EMBEDDING_DIM", "3840"))
