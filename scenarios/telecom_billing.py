import requests
import os
import json
from dotenv import load_dotenv
load_dotenv()
ELEVEN_KEY=os.getenv("ELEVEN_KEY")
ANTHROPIC_KEY=os.getenv("ANTHROPIC_KEY")
crm = {
    "a1": {"customer": "Maks",  "plan": "premium", "bill": 89.99, "due": "2026-07-01"},
    "a2": {"customer": "Piotr", "plan": "basic",   "bill": 29.99, "due": "2026-07-05"},
    "a3": {"customer": "Rafal", "plan": "premium", "bill": 89.99, "due": "2026-07-03"},
}
def get_bill(account_id):
    account=crm.get(account_id)
    if account is None:
        return {"error":"account id not found"}
    return {"bill": account["bill"], "due":account["due"]}
def greet_w_name(account_id):
    account=crm.get(account_id)
    if account is None:
        return {"error":"account id not found"}
    return {"name":account["customer"]}
def get_plan(account_id):
    account=crm.get(account_id)
    if account is None:
        return {"error":"account id not found"}
    return {"plan":account["plan"]}
tools = [
    {
        "name":"get_bill",
        "description":"The tool takes the account_id of customer x and then outputs the next total bill and the due date (i.e the invoice that will be sent to them) differs for different plans due to price and payment schemes monthly/yearly/biweekly",
        "input_schema":{
           "type": "object",
           "properties":{
              "account_id":{"type":"string", "description": "the customers account ID e.g 'a1'"}
           },
           "required":["account_id"],
        },         
    },
    {
        "name":"change_plan",
        "description":"The tool takes the account_id of customer x and the plan they said they wanted to change to and says that it requires a human for that job. Outputs a system note for the human to see and have a summary of",
        "input_schema":{
           "type": "object",
           "properties":{
                "account_id":{"type":"string", "description": "the customers account ID e.g 'a1'"},
                "new_plan":{"type":"string", "description": "the plan the the customer wants different from the current one. Plan available premium or basic"}
           },
           "required":["account_id","new_plan"]
        },
    },
]

# TTS: speak the agent's answer back to the caller

def speak(a):
    VOICE_ID = "jpIjJYWqy3b06AtLxpQx"
    response= requests.post(
         f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}",
         headers={"xi-api-key":ELEVEN_KEY},
         json={"text":a,"model_id":"eleven_flash_v2_5"}
    )
    with open("output.mp3","wb") as f:
        f.write(response.content)
    print(response.status_code)
def change_plan(account_id,new_plan):
    return{"status":"pending human aproval",
           "account_id": account_id,
            "requested_plan":new_plan}

def allowed_f_c_p(toolname):
    if toolname == "change_plan":
        return False
    return True

#loop that makes it an agent with memory instead of just a pile of functions
#sending memory + tools to llm 
#1. send user message plus tools in context assembly
#2. LLM answers directly ot says I want to call get bill with acc id A 
#3. if asks for tool -> auth gate run results feed back LLM gives final answer

def ask_llm_with_tools(messages):
    headers ={
        "x-api-key": ANTHROPIC_KEY,
        "anthropic-version":"2023-06-01",
        "content-type": "application/json",
    }
    body= {
        "model":"claude-sonnet-4-6",
        "max_tokens":400,
        "system":"You are a telecoms support agent. Reply in plain spoken prose, no mark down response tailored to TTS",
        "tools":tools,
        "messages": messages,
    }
    response= requests.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
    data=response.json()
    print(json.dumps(data, indent=2))
    # did the model request a tool?
    if data.get("stop_reason") =="tool_use":
        tool_use=None
        for block in data["content"]:
            if block["type"] == "tool_use":
                tool_use = block
                break
        name = tool_use["name"]
        args = tool_use["input"]
        print(f"[tool requested: {name} with {args}]")

        if not allowed_f_c_p(name):
            result={"error":"access denied"}
        elif name == "get_bill":
            result = get_bill(args["account_id"])
        elif name == "change_plan":
            result = change_plan(args["account_id"], args["new_plan"])
        else:
            result = {"error":"unknown tool"}

        print(f"[tool result: {result}]")
        
        messages.append({"role":"assistant", "content": data["content"]})
        messages.append({
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": tool_use["id"],
                "content": str(result)
            }],
        })
        response2 = requests.post("https://api.anthropic.com/v1/messages", headers=headers, json={**body, "messages": messages})
        data2 = response2.json()
        for block in data2["content"]:
            if block["type"] == "text":
                return block["text"]
        return "(no text reply)"
    
    for block in data["content"]:
        if block["type"] == "text":
            return block["text"]
    return "(no text reply)"
# reply = ask_llm_with_tools([{"role":"user","content":"whats the bill on a1"}])
reply = ask_llm_with_tools([{"role": "user", "content": "Please change account a1 to the basic plan."}])

print("AGENT", reply)
print("agent:", reply)
