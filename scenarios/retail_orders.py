import requests
import os
import json
import re
from dotenv import load_dotenv
load_dotenv()
ELEVEN_KEY=os.getenv("ELEVEN_KEY")
ANTHROPIC_KEY=os.getenv("ANTHROPIC_KEY")
# mock order system (Shopify-style)
orders = {
    "o1": {"customer": "Maks",  "product": "laptop_x", "status": "delayed",   "eta": "2026-06-25"},
    "o2": {"customer": "Piotr", "product": "phone_y",  "status": "lost",      "eta": None},
    "o3": {"customer": "Rafal", "product": "tablet_z", "status": "delivered", "eta": "2026-06-10"},
}

# Stock count + location; warehouse
stock = {
    "laptop_x": {"count": 5,  "location": "store_berlin"},
    "phone_y":  {"count": 0,  "location": "warehouse_only"},   # lost order's product — out of stock!
    "tablet_z": {"count": 12, "location": "store_warsaw"},
}

# Product specs (RAG source)
product_docs = [
    {"product": "laptop_x", "text": "Laptop X: 16GB RAM, 512GB SSD, 14-inch display. Compatible with all standard USB-C accessories. Two-year warranty."},
    {"product": "phone_y",  "text": "Phone Y: 6.1-inch screen, 128GB storage, dual SIM. Compatible with 5G networks. One-year warranty."},
]
def get_order_status(order_id):
    order_id=order_id.lower()
    order=orders.get(order_id)
    if order is None:
        return {"error":"order not found"}
    return {"product": order["product"],"order status":order["status"], "eta":order["eta"]}

def check_stock_product(product_name):
    product_name=product_name.lower()
    product=stock.get(product_name)
    if product is None:
        return {"error": "product not in sale or discontinued"}
    return {"count":product["count"], "location": product["location"]}

def allowed_refund(method):
    method=method.lower()
    if method =="store_credit":
        return True
    return False
# the function that uses the gate 
def proces_return(order_id,method):
    order_id=order_id.lower()
    order=orders.get(order_id)
    if order is None:
        return {"error":"order id not found"}
    if not allowed_refund(method):
        return {
            "status":"pending human approval",
            "method": method,
            "order_id": order_id,
            "note":"cash/card refund requires human approval"
        }
    return {
        "status":"Store credit issued",
        "order_id": order_id,
        "method": method,
    }
# dispatcher: routes a tool_use request to the right function

def run_tool(name,args):
    if name=="get_order_status":
        return get_order_status(args["order_id"])
    elif name =="check_stock_product":
        return check_stock_product(args["product_name"])
    elif name == "process_return":
        return proces_return(args["order_id"],args["method"])
    else:
        return {"error":"unknown tool"}

system_prompt="You are a retail support agent wired to a TTS. Reply in plain spoken prose, no markdown. Answer product-spec questions only from the provided product info."
tools=[
    {
        "name":"get_order_status",
        "description":"The tool takes the order id and checks its status and eta to customer.Possible statuses delayed, lost, out for delievery, delivered, shipped and proccessing ",
        "input_schema":{
           "type": "object",
           "properties":{
              "order_id":{"type":"string", "description": "the customers order ID e.g 'o1'"}
           },
           "required":["order_id"],
        },         
    },
    {
        "name":"check_stock_product",
        "description":"product searches stock data base by product name and outputs its stock quantity and location where it can be found.",
        "input_schema":{
           "type": "object",
           "properties":{
              "product_name":{"type":"string", "description": "the product name e.g 'phone_y'"}
           },
           "required":["product_name"],
        },         
    },
    {
        "name":"process_return",
        "description":"function take in the order id of the customer and their method of refund and acts on that information accordingly",
        "input_schema":{
           "type": "object",
           "properties":{
              "order_id":{"type":"string", "description": "the customers order ID e.g 'o1'"},
              "method":{"type":"string","description": "method of refund eg. 'store_credit' or 'card_refund'"}
           },
           "required":["order_id", "method"],
        },         
    },
]
# product-spec RAG: word-overlap retrieval scoped to the item
def retrive(question,item):
    question_words=set(re.findall(r'\w+', question.lower()))
    best=None
    score=0
    for doc in product_docs:
        if doc["product"]!=item:
            continue
        doc_words=set(re.findall(r'\w+', doc["text"].lower()))
        overlap=len(question_words&doc_words)
        if overlap>score:
            score=overlap
            best = doc
    return best
# core agentic loop. RAG here is injected up-front; alternative design: expose retrieval
# as a tool and let the model decide when to call it.
def ask_llm_with_tools_rag(messages,item=None):
    # retrieve product context first (if an item is in scope)
    system=system_prompt
    if item is not None:
        question=messages[-1]["content"]
        doc = retrive(question,item)
        if doc is not None:
            system= system_prompt+"\n\n PRODUCT INFO:\n"+doc["text"]
    headers={
        "x-api-key":ANTHROPIC_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body={
         "model": "claude-sonnet-4-6",
        "max_tokens": 500,
        "temperature":0.1,
        "system": system,
        "tools": tools,
        "messages": messages,
    }
    while True:
        response=requests.post("https://api.anthropic.com/v1/messages",headers=headers,json= {**body,"messages":messages})
        data=response.json()
        if response.status_code !=200:
            print("API ERROR: ",json.dumps(data,indent=2))
            return "api error"
    
        if data.get("stop_reason")!="tool_use":
            for block in data["content"]:
                    if block["type"] == "text":
                        return block["text"]
            return "(no text reply)"
    
        tool_use = None
        for block in data["content"]:
            if block["type"] == "tool_use":
                tool_use = block
                break
        name = tool_use["name"]
        args = tool_use["input"]
        print(f"[tool requested: {name} with {args}]")

        result = run_tool(name, args)
        print(f"[tool result: {result}]")

        messages.append({"role": "assistant", "content": data["content"]})
        messages.append({
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": tool_use["id"],
                "content": str(result),
            }],
        })
        
print(ask_llm_with_tools_rag([{"role": "user", "content": "Where is my order o2?"}]))
print(ask_llm_with_tools_rag([{"role": "user", "content": "My order o2 is lost. Send me a replacement of the same product if it's in stock."}]))
# print(ask_llm_with_tools_rag([{"role": "user", "content": "what's the warranty on laptop_x?"}], item=None))