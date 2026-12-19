"""
Retrieval-augmented answers about the Indian Penal Code.

Retrieval order for every question:
  1. Exact section numbers mentioned in the question ("IPC 460", "section 376A")
     -> looked up directly in ipc_sections.csv (instant, no ML model needed)
  2. Semantic search over the FAISS index (needs the MiniLM embedding model)
  3. Keyword search over the CSV, if the embedding model can't be loaded
     (e.g. not enough memory on a small server)
"""

import csv
import logging
import os
import re

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

CSV_PATH = os.path.join(BASE_DIR, "ipc_sections.csv")
INDEX_PATH = os.path.join(BASE_DIR, "faiss_ipc_index")

MAX_HISTORY_MESSAGES = 10
MAX_MESSAGE_CHARS = 2000

STOPWORDS = {
    "the", "and", "for", "what", "which", "who", "how", "why", "when", "does", "did", "can", "about",
    "under", "with", "this", "that", "there", "their", "from", "into", "your", "you", "say", "says",
    "explain", "tell", "law", "laws", "legal", "india", "indian", "penal", "code", "section", "ipc",
    "is", "are", "was", "were", "any", "punishment", "offence", "offense",
}


# ============================================================
# IPC DATA (CSV)
# ============================================================

_ipc_rows = None

SECTION_PATTERN = re.compile(
    r"\b(?:ipc|section|sec\.?|s\.)\s*(?:section\s*)?(\d{1,3}[a-z]?)\b",
    re.IGNORECASE,
)


def _load_ipc_rows():
    """Load the IPC CSV once into a dict keyed by section number, e.g. '460' or '376a'."""
    global _ipc_rows
    if _ipc_rows is None:
        _ipc_rows = {}
        try:
            with open(CSV_PATH, encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    key = row.get("Section", "").replace("IPC_", "").strip().lower()
                    if key and key not in _ipc_rows:
                        _ipc_rows[key] = row
        except Exception as e:
            logger.error(f"Could not read IPC CSV: {e}")
    return _ipc_rows


def format_ipc_row(row):
    return (
        f"Section: {row.get('Section', '').replace('_', ' ')}\n"
        f"Offense: {row.get('Offense', '')}\n"
        f"Punishment: {row.get('Punishment', '')}\n"
        f"{row.get('Description', '')}"
    )


def find_sections_in_text(text):
    """Return the IPC rows for any section numbers the user mentioned explicitly."""
    rows = _load_ipc_rows()
    found = []
    for num in SECTION_PATTERN.findall(text or ""):
        row = rows.get(num.lower())
        if row and row not in found:
            found.append(row)
    return found


def keyword_search(query, k=3):
    """Simple word-overlap ranking; used when the embedding model is unavailable."""
    words = {w for w in re.findall(r"[a-z]+", (query or "").lower()) if len(w) > 2 and w not in STOPWORDS}
    if not words:
        return []
    scored = []
    for row in _load_ipc_rows().values():
        offense = row.get("Offense", "").lower()
        description = row.get("Description", "").lower()
        score = sum(3 * (w in offense) + (w in description) for w in words)
        if score:
            scored.append((score, row))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [row for _, row in scored[:k]]


# ============================================================
# EMBEDDINGS + FAISS (loaded lazily, only when first needed)
# ============================================================

_embeddings = None
_vectorstore_cache = None
_vectorstore_failed = False


def get_embeddings():
    global _embeddings
    if _embeddings is None:
        from langchain_huggingface import HuggingFaceEmbeddings

        logger.info("Loading embedding model...")
        _embeddings = HuggingFaceEmbeddings(
            model_name="all-MiniLM-L6-v2",
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info("Embedding model loaded.")
    return _embeddings


def get_vector_store():
    """Return the FAISS store, or None if it can't be loaded (then keyword search is used)."""
    global _vectorstore_cache, _vectorstore_failed

    if _vectorstore_cache is not None or _vectorstore_failed:
        return _vectorstore_cache

    try:
        from langchain_community.vectorstores import FAISS

        embeddings = get_embeddings()

        if os.path.exists(INDEX_PATH):
            try:
                _vectorstore_cache = FAISS.load_local(
                    INDEX_PATH, embeddings, allow_dangerous_deserialization=True
                )
                logger.info("Loaded FAISS index from disk.")
                return _vectorstore_cache
            except Exception as e:
                logger.error(f"Error loading FAISS index, rebuilding: {e}")

        from langchain_community.document_loaders import CSVLoader

        docs = CSVLoader(file_path=CSV_PATH, encoding="utf-8").load()
        _vectorstore_cache = FAISS.from_documents(docs, embeddings)
        _vectorstore_cache.save_local(INDEX_PATH)
        logger.info("Built and saved FAISS index.")
        return _vectorstore_cache

    except Exception as e:
        # Don't retry on every request; fall back to keyword search from now on.
        logger.exception(f"Semantic search unavailable, using keyword search: {e}")
        _vectorstore_failed = True
        return None


# ============================================================
# RETRIEVAL
# ============================================================

def retrieve(query, k=3):
    """Return a list of {"content", "metadata"} dicts for the most relevant IPC sections."""
    rows = find_sections_in_text(query)
    if rows:
        return [{"content": format_ipc_row(r), "metadata": {"section": r.get("Section"), "match": "exact"}} for r in rows]

    vectorstore = get_vector_store()
    if vectorstore is not None:
        try:
            docs = vectorstore.similarity_search(query, k=k)
            return [{"content": d.page_content, "metadata": {**d.metadata, "match": "semantic"}} for d in docs]
        except Exception as e:
            logger.warning(f"Similarity search failed, using keyword search: {e}")

    return [
        {"content": format_ipc_row(r), "metadata": {"section": r.get("Section"), "match": "keyword"}}
        for r in keyword_search(query, k=k)
    ]


def _llm(max_tokens):
    from llm_model import get_llm_model

    return get_llm_model(temperature=0.2, max_tokens=max_tokens)


# ============================================================
# SEARCH PAGE: one-shot AI answer
# ============================================================

def perform_rag_search(user_query):
    logger.info(f"[RAG Search] Query: {user_query}")

    matches = retrieve(user_query, k=3)
    context_str = "\n\n".join(m["content"] for m in matches) or "No matching IPC section found."

    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate

    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            """You are Legal Aid AI, an assistant for Indian legal information.

Rules:
1. Reply only in clear, simple English.
2. Answer using ONLY the legal context below. Never invent sections or facts.
3. If the context does not answer the question, say: "The provided legal context does not contain sufficient information to answer this question accurately."
4. Mention the IPC section number when relevant.
5. Keep it short (under about 150 words). This is general information, not legal advice.

LEGAL CONTEXT:
{context}
""",
        ),
        ("human", "{input}"),
    ])

    chain = prompt | _llm(500) | StrOutputParser()
    ai_answer = chain.invoke({"context": context_str, "input": user_query})

    return {"ai_answer": ai_answer, "semantic_matches": matches}


# ============================================================
# AI CHAT PAGE: multi-turn conversation
# ============================================================

SYSTEM_PROMPT = (
    "You are Legal Aid AI, a friendly assistant that explains Indian law "
    "(mainly the Indian Penal Code) in plain language.\n\n"
    "Rules:\n"
    "- Reply only in clear, simple English.\n"
    "- Base answers on the IPC context below. If it does not cover the "
    "question, say so plainly instead of guessing, and never invent "
    "section numbers.\n"
    "- When explaining a section, use short Markdown: a one-line summary, "
    "then **Offense**, **Punishment** and a short plain-language example.\n"
    "- Keep answers under about 200 words unless the user asks for more.\n"
    "- Note when relevant that the IPC was replaced by the Bharatiya Nyaya "
    "Sanhita (BNS) from 1 July 2024 for offences committed after that date.\n"
    "- You give general legal information, not legal advice; for a real "
    "case, suggest consulting a lawyer or the free legal aid services "
    "(NALSA helpline 15100).\n"
    "- If the message is not a legal question, answer briefly and steer "
    "back to legal topics.\n\n"
    "IPC Context:\n{context}"
)


def perform_conversational_chat(chat_history):
    # Keep only recent, well-formed messages to bound prompt size
    chat_history = [
        {"role": m.get("role"), "content": str(m.get("content", ""))[:MAX_MESSAGE_CHARS]}
        for m in chat_history
        if isinstance(m, dict) and m.get("content")
    ][-MAX_HISTORY_MESSAGES:]

    logger.info(f"[Chat] {len(chat_history)} messages")

    if not chat_history:
        return "Please ask me a legal question, for example: What does IPC section 420 say?"

    latest_query = chat_history[-1]["content"]

    try:
        matches = retrieve(latest_query, k=3)
        context_str = "\n\n".join(m["content"] for m in matches) or "No specific IPC section found for this query."

        messages = [("system", SYSTEM_PROMPT.replace("{context}", context_str))]
        for msg in chat_history:
            messages.append(("human" if msg["role"] == "user" else "ai", msg["content"]))

        return _llm(800).invoke(messages).content

    except Exception as err:
        logger.exception(f"[Chat] Error: {err}")
        return (
            "I apologize, but I encountered an internal server error while processing your "
            "request. Please try again in a moment."
        )
