import httpx
import streamlit as st

API = "http://127.0.0.1:8000/ask"


def ask_api(question):
    """Return the answer as Markdown, or a readable error."""
    try:
        response = httpx.post(API, json={"question": question}, timeout=300)
    except httpx.TransportError:
        return "The API is not reachable. Start it and ask again."
    if response.status_code != 200:
        return "Something went wrong. Check that Ollama is running and ask again."
    result = response.json()
    if not result["links"]:
        return result["answer"]
    facts = "\n".join(f"- {fact}" for fact in result["answer"].split("\n"))
    sources = "\n".join(f"{n}. [{link['title'].replace('[', '(').replace(']', ')')}]({link['url']})"
                        for n, link in enumerate(result["links"], 1))
    # Streamlit would show text between two dollar signs as a formula
    return f"{facts}\n\n**Sources**\n\n{sources}".replace("$", r"\$")


st.set_page_config(page_title="Tech News Digest", page_icon="📰")
st.title("Tech News Digest")
st.caption("Answers come from the saved articles, and every fact is checked against its source. "
           "Each question is answered on its own.")

# Streamlit runs this file again after every message, so the history lives in the session
messages = st.session_state.setdefault("messages", [])
for message in messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.text(message["text"])
        else:
            st.markdown(message["text"])

if question := st.chat_input("What is new in Git 2.98?", max_chars=500):
    st.chat_message("user").text(question)
    with st.chat_message("assistant"), st.spinner("Searching and checking the facts..."):
        answer = ask_api(question)
        st.markdown(answer)
    messages += [{"role": "user", "text": question}, {"role": "assistant", "text": answer}]
