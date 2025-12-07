# Query Wikipedia Live

A CLI tool that answers your questions by searching Wikipedia and using Llama 3.1:8B (via Ollama) to provide intelligent, context-based answers.

**Features local SQLite caching** for faster repeated queries!

## How It Works

1. You ask a question
2. The app searches Wikipedia for relevant articles
3. It checks the local cache for each article (⚡ instant if cached)
4. For uncached articles, it fetches from Wikipedia and saves to cache
5. The content is sent to Llama 3.1:8B as context
6. The LLM provides an answer based on the Wikipedia information

## Prerequisites

- **Python 3.10+**
- **Ollama** installed and running with the `llama3.1:8b` model

## Setup

### 1. Install Ollama (if not already installed)

```bash
curl -fsSL https://ollama.com/install.sh | sh
```

### 2. Pull the Llama 3.1:8B model

```bash
ollama pull llama3.1:8b
```

### 3. Make sure Ollama is running

```bash
ollama serve
```

(Keep this running in a separate terminal, or it may already be running as a service)

### 4. Install Python dependencies

```bash
cd /home/cal/Desktop/query-wikipedia-live
pip install -r requirements.txt
```

## Usage

### Interactive Mode

Run without arguments to enter interactive mode:

```bash
python wiki_query.py
```

Then type your questions and get answers. Type `quit` or `exit` to stop.

### Single Query Mode

Pass your question as a command line argument:

```bash
python wiki_query.py "What is quantum computing?"
python wiki_query.py "Who invented the telephone?"
python wiki_query.py "Explain the theory of relativity"
```

### Cache Management

The app caches Wikipedia articles locally in `cache/wikipedia_cache.db`. Use these commands:

```bash
# View cache statistics
python wiki_query.py cache

# Clear all cached articles  
python wiki_query.py "cache clear"

# Remove only expired articles (older than 7 days)
python wiki_query.py "cache clean"
```

In interactive mode, just type `cache`, `cache clear`, or `cache clean`.

## Example

First query (fetches from web):
```
$ python wiki_query.py "What is the capital of France?"

🔍 Searching Wikipedia for: What is the capital of France?
📚 Found 3 relevant article(s): Paris, France, Île-de-France
   📄 Fetching: Paris [from web 🌐]
   📄 Fetching: France [from web 🌐]
   📄 Fetching: Île-de-France [from web 🌐]

🤖 Asking llama3.1:8b...

------------------------------------------------------------
Based on the Wikipedia context, Paris is the capital and largest city 
of France...
------------------------------------------------------------
```

Second query about France (uses cache - instant!):
```
$ python wiki_query.py "What is France known for?"

🔍 Searching Wikipedia for: What is France known for?
📚 Found 3 relevant article(s): France, French cuisine, Tourism in France
   📄 Fetching: France [cached ⚡]
   📄 Fetching: French cuisine [from web 🌐]
   📄 Fetching: Tourism in France [from web 🌐]
...
```

## Configuration

You can modify these settings at the top of `wiki_query.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `MAX_SEARCH_RESULTS` | 3 | Number of Wikipedia articles to fetch |
| `MAX_CONTENT_LENGTH` | 4000 | Max characters per article (to fit in context) |
| `MODEL_NAME` | llama3.1:8b | Ollama model to use |
| `OLLAMA_API_URL` | http://localhost:11434/api/generate | Ollama API endpoint |
| `CACHE_EXPIRY_DAYS` | 7 | Days before cached articles are refreshed |
| `CACHE_DIR` | ./cache | Directory where cache database is stored |

## Troubleshooting

### "Could not connect to Ollama"
Make sure Ollama is running:
```bash
ollama serve
```

### "Model not found"
Pull the model first:
```bash
ollama pull llama3.1:8b
```

### No Wikipedia results
Try rephrasing your question with more specific keywords.

## License

MIT
