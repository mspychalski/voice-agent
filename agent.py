import requests
import time
import re
import os
from dotenv import load_dotenv

load_dotenv()                              # reads the .env file
ELEVEN_KEY = os.getenv("ELEVEN_KEY")       # pulls the value by its name
ANTHROPIC_KEY = os.getenv("ANTHROPIC_KEY")
print("ELEVEN_KEY loaded:", ELEVEN_KEY is not None) 
def clean_for_speech(text):
    text = re.sub(r'[#*_`]', '', text)      # remove # * _ ` (markdown symbols)
    text = re.sub(r'\s+', ' ', text)        # collapse extra whitespace
    return text.strip()
def speak(a):
    VOICE_ID = "jpIjJYWqy3b06AtLxpQx"  # ElevenLabs voice_id (my cloned voice — swap in any voice_id)
    response = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}",
        headers={"xi-api-key": ELEVEN_KEY},
        json={"text": a,"model_id": "eleven_multilingual_v2"},
)

    print(response.status_code)
    cost= response.headers.get("character-cost")# TTS bills by character
    print(f"TTS character cost: {cost}")
    with open("output.mp3","wb" ) as f: # save the audio bytes to a file
        f.write(response.content)
    # print(dict(response.headers))    # run once to see what's actually there
    print("saved output.mp3")
def transcribe(audio_path):
    with open(audio_path, "rb") as f:
        response = requests.post(
            "https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key":ELEVEN_KEY},
            data={"model_id":"scribe_v1"},
            files={"file": f}
        )
    print(response.status_code)
    if response.status_code !=200:
        print(response.text)
        return None
    data=response.json()
    return data["text"]
# lightweight keyword-overlap RAG over company docs (no vector embeddings — see README limitations)
# wired-in version: scenarios/telecom_policy_rag.py
docs = [
    {"id": "refund",   "text": "Refund policy: Customers can request a full refund within 30 days of purchase. After 30 days, no refunds are issued. Refunds are processed within 5 business days."},
    {"id": "shipping", "text": "Shipping policy: Standard shipping takes 3-5 business days and costs 5 dollars. Express shipping takes 1-2 days and costs 15 dollars. We ship to Poland and the EU only."},
    {"id": "hours",    "text": "Support hours: Our support team is available Monday to Friday, 9am to 6pm Central European Time. We are closed on weekends and Polish public holidays."},
]
def retrive(question, docs):
    question_words = set (question.lower().split())# question as a set of unique words
    best = None
    best_score= 0
    for doc in docs:
        doc_words=set(doc["text"].lower().split())
        overlap = len(question_words&doc_words) # set intersection = words in common
        if overlap > best_score:
            best_score= overlap
            best = doc 
    return best  # most relevant doc wins (simple champion scan by word overlap)
tools = [
    {
        "name": "get_policy_status",
        "description": "Look up a customer's insurance policy details by their policy ID. Returns customer name, plan, status, and renewal date.",
        "input_schema": {
            "type": "object",
            "properties": {
                "policy_id": {"type": "string", "description": "The policy ID, e.g. 'p1'"}
            },
            "required": ["policy_id"],
        },
    },
    {
        "name": "add_note",
        "description": "Append a note to a customer's policy record. Does not overwrite existing notes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "policy_id": {"type": "string"},
                "note": {"type": "string"},
            },
            "required": ["policy_id", "note"],
        },
    },
]
def allowed(tool_name, args):
    # toy: allow reads always, gate writes to certain policies
    if tool_name == "add_note" and args.get("policy_id") == "p1":
        return False        # pretend current user can't write to p1
    return True
def get_policy_status(policy_id):
    return crm.get(policy_id.lower(), {"error": "policy not found"})
def add_note(policy_id, note):
    if policy_id not in crm:
        return {"error": "policy not found"}
    crm[policy_id].setdefault("notes", []).append(note)    # append, never overwrite
    print(f"[CRM updated] {policy_id} notes: {crm[policy_id]['notes']}")
    return {"ok": True, "notes": crm[policy_id]["notes"]}
crm = {
    "p1": {"customer": "Maks",  "plan": "premium", "status": "active",   "renewal": "2026-09-01"},
    "p2": {"customer": "Piotr", "plan": "basic",   "status": "expired",  "renewal": "2026-01-15"},
    "p3": {"customer": "Rafal", "plan": "premium", "status": "active",   "renewal": "2026-12-20"},
}
def ask_llm_with_tools(messages):
    system_prompt="Your response will be spoken by a TTS system. Reply in plain conversational prose only. Never use markdown, bullet points, asterisks, hashtags or emojis. Write the way people speak, not the way you format for screen "
    body = {
        "model": "claude-sonnet-4-6",
        "max_tokens": 400,
        "system": system_prompt,
        "tools": tools,
        "messages": messages,
    }
    headers = {
        "x-api-key": ANTHROPIC_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json" 
    }
    # call the API
    response = requests.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
    data = response.json()
    if response.status_code != 200:
        print("LLM error:", data)
        return "BAD"
# did the model request a tool? (stop_reason == "tool_use")
    if data.get("stop_reason") == "tool_use":
        # find the tool_use block
        tool_use = None
        for block in data["content"]:
            if block["type"] == "tool_use":
                tool_use = block
                break
        print(f"[tool called: {tool_use['name']} with {tool_use['input']}]")

        # AUTH GATE runs BEFORE any tool executes — the model proposes, code disposes
        name = tool_use["name"]
        args = tool_use["input"]

        if not allowed(name, args):                          # AUTH GATE first
            result = {"error": "access denied"}
        elif name == "get_policy_status":
            result = get_policy_status(args["policy_id"])
        elif name == "add_note":
            result = add_note(args["policy_id"], args["note"])
        else:
            result = {"error": "unknown tool"}
        # append assistant turn (tool_use) + tool_result with its tool_use_id — the mandatory two-turn protocol
        messages.append({"role": "assistant", "content": data["content"]})
        messages.append({
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": tool_use["id"],
                "content": str(result),
            }],
        })
        # second call: the model answers with the tool result in context
        response2 = requests.post("https://api.anthropic.com/v1/messages", headers=headers, json={**body, "messages": messages})
        data2 = response2.json()
        if response2.status_code != 200:
            print("LLM error 2:", data2)
            return "BAD"
        for block in data2["content"]: # reply may contain multiple blocks; return the text one
            if block["type"] == "text":
                return block["text"]
        return "(no text reply)"
    
    for block in data["content"]:  # no tool requested — return the plain text reply
        if block["type"] == "text":
            return block["text"]
    return "(no text reply)"



# A RAG-only variant of this call (context injected into the system prompt)
# lives in scenarios/telecom_policy_rag.py

conversation = []
while True:
    audio_path= input("Audio file (or 'quit'): ")
    if audio_path=="quit":
        break
    t0=time.perf_counter()
    user_text= transcribe(audio_path)# transcribes audio path 
    t_stt=time.perf_counter()-t0 #STT counter
    if not user_text: #transcribe failed i.e skip
        continue
    print("You said:", user_text)# see what it heard
    # doc=retrive(user_text,docs)
    # context= doc["text"] if doc else None
    # if doc:
    #     print(f"[retrived doc: {doc['id']}]")

    conversation.append({"role":"user", "content": user_text}) # record the inputs
    t0=time.perf_counter()
    reply = ask_llm_with_tools(conversation)
    t_llm=time.perf_counter() -t0
    conversation.append({"role":"assistant", "content": reply})
    # record the assistant turn
    print("Agent:",reply)
    t0=time.perf_counter()
    speak(clean_for_speech(reply))
    t_tts=time.perf_counter()-t0

    total=t_stt+t_llm+t_tts
    print(f"STT {t_stt:.2f}s | LLM {t_llm:.2f}s | TTS {t_tts:.2f}s | TOTAL {total:.2f}s")
