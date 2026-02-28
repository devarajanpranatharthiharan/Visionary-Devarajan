import os
import streamlit as st
import pandas as pd
from dotenv import load_dotenv

# ==============================
# 🔐 Load Environment Variables
# ==============================
load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not GROQ_API_KEY:
    st.error("GROQ_API_KEY not found in .env file")
    st.stop()

# ==============================
# 📦 LangChain Imports
# ==============================

from langchain_community.document_loaders import PyPDFLoader, Docx2txtLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_groq import ChatGroq
from langchain_classic.chains import create_retrieval_chain
from langchain_classic.chains.combine_documents import create_stuff_documents_chain
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.documents import Document


# ==============================
# 🎨 Page Config
# ==============================

st.set_page_config(
    page_title="Groq Smart RAG",
    page_icon="🤖",
    layout="wide"
)

st.markdown(
    "<h2 style='text-align:center;'>🚀 Groq RAG Split Q&A Dashboard</h2>",
    unsafe_allow_html=True
)

# ==============================
# 📂 File Loading
# ==============================

def load_pdf(path):
    loader = PyPDFLoader(path)
    docs = loader.load()
    for doc in docs:
        doc.metadata["source"] = path
    return docs


def load_docx(path):
    loader = Docx2txtLoader(path)
    docs = loader.load()
    for doc in docs:
        doc.metadata["source"] = path
    return docs


def load_excel(path):
    df = pd.read_excel(path)
    text = df.to_string()
    return [Document(page_content=text, metadata={"source": path})]


def load_files(folder, file_type):
    docs = []

    if not os.path.exists(folder):
        return docs

    for file in os.listdir(folder):
        path = os.path.join(folder, file)

        if file_type == "pdf" and file.endswith(".pdf"):
            docs.extend(load_pdf(path))

        elif file_type == "excel" and file.endswith((".xlsx", ".xls")):
            docs.extend(load_excel(path))

        elif file_type == "docx" and file.endswith(".docx"):
            docs.extend(load_docx(path))

    return docs


# ==============================
# 🧠 Build Vector Store (Cached)
# ==============================

@st.cache_resource
def build_vector_store():

    documents = []
    documents.extend(load_files(r"D:\Python Ai\PDF", "pdf"))
    documents.extend(load_files(r"D:\Python Ai\EXCEL", "excel"))
    documents.extend(load_files(r"D:\Python Ai\Docs", "docx"))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200
    )

    split_docs = splitter.split_documents(documents)

    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )

    return FAISS.from_documents(split_docs, embeddings)


vector_store = build_vector_store()

# ==============================
# 🤖 Groq LLM Setup
# ==============================

llm = ChatGroq(
    model_name="llama-3.3-70b-versatile",
    temperature=0
)

prompt = ChatPromptTemplate.from_template("""
You are a helpful assistant.
Answer ONLY from the provided context.

Context:
{context}

Question:
{input}
""")

document_chain = create_stuff_documents_chain(llm, prompt)

retrieval_chain = create_retrieval_chain(
    vector_store.as_retriever(),
    document_chain
)

# ==============================
# 💾 Session History
# ==============================

if "qa_history" not in st.session_state:
    st.session_state.qa_history = []

# ==============================
# 📝 Input Box
# ==============================

user_prompt = st.text_input("Ask your question:")

if user_prompt:

    with st.spinner("Generating answer..."):
        result = retrieval_chain.invoke({"input": user_prompt})
        answer = result["answer"]

    # Store question-answer pair
    st.session_state.qa_history.append(
        {"question": user_prompt, "answer": answer}
    )

# ==============================
# 📊 Aligned Split Layout
# ==============================

st.markdown("---")

st.markdown("### 🟢 Questions & 🔵 Answers")

for item in st.session_state.qa_history:

    col1, col2 = st.columns([1, 1])

    # LEFT → Question
    with col1:
        st.markdown(f"""
        <div style="
            background-color:#FFFFFF;
            color:#000000;
            padding:18px;
            border-radius:12px;
            margin-bottom:20px;
            border-left:5px solid #4CAF50;
            box-shadow:0px 3px 8px rgba(0,0,0,0.08);
            min-height:100%;
        ">
            <b>Question:</b><br><br>
            {item["question"]}
        </div>
        """, unsafe_allow_html=True)

    # RIGHT → Answer
    with col2:
        st.markdown(f"""
        <div style="
            background-color:#FFFFFF;
            color:#000000;
            padding:18px;
            border-radius:12px;
            margin-bottom:20px;
            border-left:5px solid #3B82F6;
            box-shadow:0px 3px 8px rgba(0,0,0,0.08);
            min-height:100%;
        ">
            <b>Answer:</b><br><br>
            {item["answer"]}
        </div>
        """, unsafe_allow_html=True)
