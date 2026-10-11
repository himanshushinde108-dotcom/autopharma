import os
import sys
from dotenv import load_dotenv, find_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_agent  # <-- Using the latest import!
from agent_tools import ensembl_variant_predictor, drug_target_search, pubmed_literature_search
from agent_tools import ensembl_variant_predictor, drug_target_search, fetch_alphafold_structure
import time 

load_dotenv(find_dotenv())

def initialize_agent():
    """Validates environment and builds the LangGraph agent."""
    if not os.environ.get("GOOGLE_API_KEY"):
        print("\n[CRITICAL ERROR] GOOGLE_API_KEY is missing from the .env file.")
        sys.exit(1)

    llm = ChatGoogleGenerativeAI(
        model="gemini-3.8-flash",
        temperature=0.1,
        max_retries=3,
        timeout=30
    )

    tools = [ensembl_variant_predictor, drug_target_search, fetch_alphafold_structure, pubmed_literature_search]

    # Clean, modern initialization with no deprecated keyword arguments
    return create_agent(llm, tools)


import time

def run_analysis(agent, prompt, max_retries=3):
    """Feeds a prompt to the agent and returns the output, with automatic retries for API timeouts."""
    
    for attempt in range(1, max_retries + 1):
        try:
            # We pass the system instruction as the first message to avoid deprecation warnings
            system_instruction = """
        You are AutoPharma, an expert clinical bioinformatics AI.
        Your objective is to analyze genetic mutations and find repurposable drugs.
        
        RULES:
        1. ALWAYS use ensembl_variant_predictor first to identify the gene.
        2. Then, use drug_target_search to find FDA-approved drugs.
        3. LITERATURE VERIFICATION: Once you find a drug candidate, use pubmed_literature_search 
           (e.g., "TP53 AND Eprenetapopt") to find supporting literature. You MUST include PMIDs in your final report.
        4. WET LAB TRIGGER: If no approved drugs are found or the variant is completely unknown/novel, 
           call fetch_alphafold_structure using the gene or UniProt symbol.
        5. When concluding an unknown/undruggable case, you MUST include the phrase: 
           "⚠️ No approved drug matched. Target candidate detected. Transfer to Wet Lab recommended."
        6. Always provide structured, objective medical summaries without speculative claims.
        """
            
            messages = [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ]
            
# Invoke the agent
            response = agent.invoke({"messages": messages})
            raw_content = response["messages"][-1].content
            
            # Gemini 2.0 sometimes returns a list of blocks instead of a plain string.
            # This safely extracts just the text so React can read it.
            if isinstance(raw_content, list):
                return raw_content[0].get("text", str(raw_content))
            else:
                return str(raw_content)
            
        except Exception as e:
            error_msg = str(e)
            # Catch both 504 Timeouts and 429 Rate Limits
            if "504" in error_msg or "DEADLINE_EXCEEDED" in error_msg or "429" in error_msg:
                print(f"  [⚠️ API Timeout/Rate Limit] Hit a roadblock (Attempt {attempt}/{max_retries}). Resting for 20 seconds...")
                time.sleep(20)
            else:
                # If it's a completely different code error, print it and stop
                print(f"  [CRITICAL ERROR] Unhandled failure: {error_msg}")
                return f"Analysis failed: {error_msg}"
                
    # If the loop finishes all retries without returning, it failed completely
    return "Analysis safely aborted for this mutation due to persistent network timeouts."
    
    # We pass the system instruction natively as the very first message
    inputs = {"messages": [
        ("system", system_instruction),
        ("user", user_prompt)
    ]}
    
    try:
        for event in agent.stream(inputs, stream_mode="values"):
            message = event["messages"][-1]
            
            if hasattr(message, "tool_calls") and message.tool_calls:
                for tool_call in message.tool_calls:
                    print(f"  [Agent Action] -> Invoking Tool: '{tool_call['name']}' with arguments: {tool_call['args']}")
            
            elif message.type == "ai" and message.content:
                print(f"\n[AutoPharma Final Report]:\n{message.content}\n")
                
    except Exception as e:
        print(f"\n[CRITICAL SYSTEM FAILURE] The agent workflow collapsed: {str(e)}")
        print("Safely aborting current patient analysis.")