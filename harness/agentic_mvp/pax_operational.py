"""Native Pax import target; missing or invalid configuration fails closed."""
import os
from .operational import load_agent
agent=load_agent(os.environ['ARL_AGENTIC_CONFIG'],managed=True)
