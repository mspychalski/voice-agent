import requests
import os
import json
from dotenv import load_dotenv
load_dotenv()
ELEVEN_KEY=os.getenv("ELEVEN_KEY")
ANTHROPIC_KEY=os.getenv("ANTHROPIC_KEY")
crm = {
    "a1": {"customer": "Maks",  "plan": "premium", "bill": 89.99, "due": "2026-07-01","data_remaining_in_gb": 12},
    "a2": {"customer": "Piotr", "plan": "basic",   "bill": 29.99, "due": "2026-07-05","data_remaining_in_gb": 1},
    "a3": {"customer": "Rafal", "plan": "premium", "bill": 89.99, "due": "2026-07-03","data_remaining_in_gb": 9},
}
# scenario: data-balance reads + gated top-up writes (top-ups over 5 GB escalate to a human)


def get_data_balance(account_id):
    account_id=account_id.lower()
    account=crm.get(account_id)
    if account is None:
        return {"error":"account not found"}
    if account["plan"]=="basic":
        return {"data_remaining_in_gb":account["data_remaining_in_gb"],"Data_that_comes_with_plan":5}
    elif account["plan"]=="premium":
        return {"data_remaining_in_gb":account["data_remaining_in_gb"],"Data_that_comes_with_plan":15}
    else:
        return {"error":"unknown user"}
    
#top up is seperate charge
def allowed_top_up(account_id,gb):
    if gb > 5:
        return False
    return True
def top_up(account_id,gb):
    account_id=account_id.lower()
    account=crm.get(account_id)
    if account is None:
        return {"error":"account not found"}
    charge=gb*1
    return {"status": "accepted",
            "account_id": account_id,
            "gb_added": gb,
            "one_off_charge_eur": charge}
tools=[
    {
        "name":"top_up",
        "description":"The tool takes the customer with verified account id and adds a top up. The top up is measured in integers and is the amount of extra gigabytes requested.",
        "input_schema":{
           "type": "object",
           "properties":{
              "account_id":{"type":"string", "description": "the customers account ID e.g 'a1'"},
              "gb":{"type":"integer", "description": "Amount of extra GB requested"}
           },
           "required":["account_id","gb"],
        },         
    },
]

#region ANTI-PATTERN (kept for reference): one function acting as both gate and action
# def allowed_top_up_max_5(account_id,top_up_requested):
#     if top_up_requested>5:
#         return {"status":"pending human aproval",
#            "account_id": account_id,
#             "requested_top_up":top_up_requested}
#     return {"status":"accepted",
#             "account_id" : account_id,
#             "requested_top_up":top_up_requested,
#             "extra_charge_in_euro": top_up_requested*1}
#endregion

def ask_llm_with_tools(messages):
    headers = {
        "x-api-key":ANTHROPIC_KEY,
        "anthropic-version":"2023-06-01",
        "content-type":"application/json",
    }
    body = {
        "model": "claude-sonnet-4-6",
        "max_tokens":400,
        "system": "You are a telecoms support agent. Reply in plain spoken prose, no markdown, tailored to TTS.",
        "tools":tools,
        "messages":messages,
    }
    response = requests.post("https://api.anthropic.com/v1/messages",headers=headers,json=body)
    data=response.json()

    if data.get("stop_reason") == "tool_use":
        tool_use=None
        for block in data["content"]:
            if block["type"]=="tool_use":
                tool_use=block
                break
        name= tool_use["name"] 
        args= tool_use["input"]
        print(f"[tool requested: {name} with {args}]")

        if name=="get_data_balance":#read function
            result=get_data_balance(args["account_id"])
        elif name == "top_up": # append/write/action funcition stored inside json dumps at the end 
            if not allowed_top_up(args["account_id"],args["gb"]):  # smart gate style i.e if allowed is false 
                result={"status":"pending human aproval",
                    "account_id": args["account_id"],
                    "requested_top_up":args["gb"]}
            else:
                result =top_up(args["account_id"],args["gb"])
        else:
            result={"error": "unknown tool"}
        print(f"[tool result: {result}]")

        messages.append({"role":"assistant","content":data["content"]})
        messages.append({
            "role":"user",
            "content":[{
                "type":"tool_result",
                "tool_use_id":tool_use["id"],
                "content":str(result),
            }],
        })
        response2 = requests.post("https://api.anthropic.com/v1/messages",headers=headers,json={**body,"messages": messages})
        data2=response2.json()
        for block in data2["content"]:
            if block["type"]=="text":
                return block["text"]
        return "(no text reply)"
    for block in data["content"]:
        if block["type"] == "text":
            return block["text"]
    return "(no text reply)"
def speak(text):
    VOICE_ID="jpIjJYWqy3b06AtLxpQx"
    response=requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}",
        headers={"xi-api-key":ELEVEN_KEY},
        json={"text":text, "model_id": "eleven_flash_v2_5"},
    )
    with open("output_telecom_1_2.mp3", "wb") as f:
        f.write(response.content)
    print(f"[TTS saved: output_telecom_1_2.mp3 | status {response.status_code}]")
reply= ask_llm_with_tools([{"role":"user", "content": "add 3 gigs to account A1"}])
print("agent: ", reply)
speak(reply)