# RAG variant: retrieval filtered by the caller's plan; low temperature for policy answers
# NOTE: keyword overlap needs punctuation-tolerant tokenization; vector embeddings are the natural upgrade (see README)
import re
import requests
import os
import json
from dotenv import load_dotenv
load_dotenv()
ELEVEN_KEY = os.getenv("ELEVEN_KEY")
ANTHROPIC_KEY = os.getenv("ANTHROPIC_KEY")
policy_docs = [
    {"id": "roaming_premium", "plan": "premium", "text": "Premium plan roaming: includes free roaming across the EU and the United States. Data abroad is charged at your normal domestic rate with no surcharge."},
    {"id": "roaming_basic",   "plan": "basic",   "text": "Basic plan roaming: includes free roaming across the EU only. Roaming outside the EU, including the US, is not included and requires a paid add-on."},
    {"id": "cancellation",    "plan": "all",     "text": "Cancellation policy: customers within their first 12-month contract pay an early termination fee equal to the remaining monthly charges. After 12 months there is no cancellation fee."},
    {"id": "voicemail",       "plan": "all",     "text": "Voicemail setup: dial 123 from your phone, follow the prompts to record a greeting and set a PIN. Voicemail is included free on all plans."},
]
crm = {
    "a1": {"customer": "Maks",  "plan": "premium"},
    "a2": {"customer": "Piotr", "plan": "basic"},
    "a3": {"customer": "Rafal", "plan": "premium"},
}
def get_plan(account_id):
    account_id=account_id.lower()
    account=crm.get(account_id)
    if account is None:
        return None  # keep both return shapes consistent
    return account["plan"]

def retrive(question,plan):
    question_words=set(re.findall(r'\w+', question.lower()))
    best=None
    best_score=0
    for doc in policy_docs:
        if doc["plan"] != "all" and doc["plan"]!=plan:
            continue
        doc_words=set(re.findall(r'\w+', doc["text"].lower()))
        overlap=len(question_words&doc_words)
        if overlap>best_score:
            best_score=overlap
            best=doc
    return best 
def ask_llm_rag(question,account_id):
    #get the correct plan by account ID
    plan = get_plan(account_id)
    if plan is None:
        return "Could not find that account"
    
    #get the correct doc 
    doc=retrive(question,plan)
    if doc is None:
        return "I dont have information on that topic"
    context=doc["text"]
    print(f"[retrieved: {doc['id']} | plan: {plan}]")
# context-injected system prompt
    system_prompt = (
        "You are a telecoms support agent. Reply in plain spoken prose, no markdown; your words will be voiced by a TTS. "
        "Answer using only the following company information. "
        "If it does not cover the question, say you don't have that information. "
        f"Policy information :\n{context}"
    )
    headers={
        "x-api-key":ANTHROPIC_KEY,
        "anthropic-version":"2023-06-01",
        "content-type":"application/json",
    }
    body={
        "model":"claude-sonnet-4-6",
        "max_tokens":300,
        "temperature":0.1, 
        "system": system_prompt,
        "messages": [{"role": "user", "content": question}],
    }
    response = requests.post("https://api.anthropic.com/v1/messages",headers=headers,json=body)
    data=response.json()
    if response.status_code != 200:
        print("API ERROR :",json.dumps(data, indent=2))
        return "api error"
    return data["content"][0]["text"]
# print(ask_llm_rag("what is your roaming policy in the US?", "a2"))
# print(ask_llm_rag("what is your roaming policy in the US?", "a1"))
# print(ask_llm_rag("what is your cancellation policy", "a1"))
# print(ask_llm_rag("what is your cancelation policy", "a2"))



def speak(text):
    VOICE_ID="jpIjJYWqy3b06AtLxpQx"
    response=requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}",
        headers={"xi-api-key":ELEVEN_KEY},
        json={"text":text, "model_id": "eleven_flash_v2_5"},
    )
    with open("output_telecom_1_3.mp3", "wb") as f:
        f.write(response.content)
    print(f"[TTS saved: output_telecom_1_3.mp3 | status {response.status_code}]")
reply= ask_llm_rag("what is your cancelation policy", "a2")
print("agent: ", reply)
speak(reply)