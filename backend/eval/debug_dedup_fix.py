import os
import sys
sys.path.insert(0, "backend")
# Evals stay on Gemini (llm.GEMINI_MODEL) whatever LLM_PROVIDER the app uses: the paper's numbers
# and the eval cache keys (qa.MODEL_NAME) must stay reproducible.
os.environ["LLM_PROVIDER"] = "gemini"

from qa import ask_question

response = ask_question("How do courts distinguish murder under IPC Section 300 from culpable homicide?")
print("sources_used:", response["sources_used"])
print("verified:", response["verified"])
print("unverified_citations:", response["unverified_citations"])