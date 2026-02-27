"""QuantClaw — CLI Interface
Rich terminal chat with streaming output and agent visibility.
"""

import asyncio
import sys
import time
from quantclaw import QuantClaw


BANNER = r"""
 ██████╗ ██╗   ██╗ █████╗ ███╗   ██╗████████╗ ██████╗██╗      █████╗ ██╗    ██╗
██╔═══██╗██║   ██║██╔══██╗████╗  ██║╚══██╔══╝██╔════╝██║     ██╔══██╗██║    ██║
██║   ██║██║   ██║███████║██╔██╗ ██║   ██║   ██║     ██║     ███████║██║ █╗ ██║
██║▄▄ ██║██║   ██║██╔══██║██║╚██╗██║   ██║   ██║     ██║     ██╔══██║██║███╗██║
╚██████╔╝╚██████╔╝██║  ██║██║ ╚████║   ██║   ╚██████╗███████╗██║  ██║╚███╔███╔╝
 ╚══▀▀═╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═══╝   ╚═╝    ╚═════╝╚══════╝╚═╝  ╚═╝ ╚══╝╚══╝
      ⚡  Quantum Multi-Agent AI  |  v1.0.0  |  type /help for commands
"""

HELP = """
┌─────────────────────────── COMMANDS ───────────────────────────┐
│  /web      Toggle web search ON/OFF (currently shown in prompt) │
│  /code     Toggle code execution ON/OFF                         │
│  /agents   Show which agents were used in last response         │
│  /memory   Show recent memories                                 │
│  /status   Show system status & model stats                     │
│  /clear    Clear conversation memory                            │
│  /exit     Quit QuantClaw                                       │
└─────────────────────────────────────────────────────────────────┘
"""

AGENT_COLORS = {
    "researcher": "\033[94m",   # Blue
    "coder":      "\033[92m",   # Green
    "analyst":    "\033[96m",   # Cyan
    "creative":   "\033[95m",   # Magenta
    "security":   "\033[91m",   # Red
    "planner":    "\033[93m",   # Yellow
}
RESET = "\033[0m"
BOLD  = "\033[1m"
DIM   = "\033[2m"


def color_agents(agents: list) -> str:
    parts = []
    for a in agents:
        c = AGENT_COLORS.get(a, "\033[97m")
        parts.append(f"{c}●{a}{RESET}")
    return "  ".join(parts)


async def run_cli():
    print(BANNER)
    print(f"{DIM}Initializing QuantClaw...{RESET}")
    qc = QuantClaw()
    print(f"{BOLD}Ready!{RESET} {DIM}Type your question or /help{RESET}\n")

    web_on = False
    code_on = False
    last_agents = []
    session = f"cli-{int(time.time())}"

    while True:
        # Build prompt
        flags = []
        if web_on:  flags.append("🌐web")
        if code_on: flags.append("⚙️code")
        flag_str = f" [{', '.join(flags)}]" if flags else ""

        try:
            user_input = input(f"\n{BOLD}You{flag_str} ›{RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print(f"\n{DIM}Goodbye!{RESET}")
            break

        if not user_input:
            continue

        # Commands
        if user_input.startswith("/"):
            cmd = user_input.lower()

            if cmd == "/help":
                print(HELP)

            elif cmd == "/web":
                web_on = not web_on
                status = "ON 🌐" if web_on else "OFF"
                print(f"{DIM}Web search: {status}{RESET}")

            elif cmd == "/code":
                code_on = not code_on
                status = "ON ⚙️" if code_on else "OFF"
                print(f"{DIM}Code execution: {status}{RESET}")

            elif cmd == "/agents":
                if last_agents:
                    print(f"Last query used: {color_agents(last_agents)}")
                else:
                    print(f"{DIM}No queries yet.{RESET}")

            elif cmd == "/memory":
                memories = qc.memory.get_learnings(limit=5)
                if not memories:
                    print(f"{DIM}No learnings yet.{RESET}")
                else:
                    print(f"\n{BOLD}Recent Learnings:{RESET}")
                    for m in memories:
                        print(f"  {DIM}•{RESET} {m['lesson'][:120]}")

            elif cmd == "/status":
                st = qc.status()
                mem = st["memory"]
                audit = st["audit"]
                print(f"\n{BOLD}QuantClaw Status{RESET}")
                print(f"  Memories stored : {mem['long_term_memories']}")
                print(f"  Learnings       : {mem['learnings']}")
                print(f"  Audit events    : {audit['total_events']}")
                print(f"  Blocked attempts: {audit['blocked_count']}")
                print(f"\n{BOLD}Model Stats:{RESET}")
                for m, s in st["router"].items():
                    if s["calls"] > 0:
                        print(f"  {m[:40]:<40} calls={s['calls']}  latency={s['avg_latency']}s")

            elif cmd in ("/exit", "/quit"):
                print(f"\n{DIM}Goodbye!{RESET}")
                break

            elif cmd == "/clear":
                qc.memory.clear_conversation()
                print(f"{DIM}Conversation cleared.{RESET}")

            else:
                print(f"{DIM}Unknown command. Type /help{RESET}")

            continue

        # Run quantum reasoning
        print(f"\n{DIM}⚛️  Quantum branching...{RESET}", end="", flush=True)
        try:
            result = await qc.ask(
                user_input,
                session_id=session,
                enable_web=web_on,
                enable_code=code_on,
            )
        except Exception as e:
            print(f"\n{AGENT_COLORS['security']}Error: {e}{RESET}")
            continue

        last_agents = result.get("agents", [])

        # Print result
        print(f"\r", end="")  # Clear "Quantum branching..." line

        # Agent indicator
        if last_agents:
            print(f"{DIM}Agents: {color_agents(last_agents)}{RESET}")

        # Critic score
        score = result.get("critic_score")
        refinements = result.get("refinements", 0)
        latency = result.get("latency", 0)
        meta_parts = []
        if score:
            meta_parts.append(f"quality={score:.1f}/10")
        if refinements:
            meta_parts.append(f"refined×{refinements}")
        meta_parts.append(f"{latency}s")
        print(f"{DIM}[{' · '.join(meta_parts)}]{RESET}\n")

        # Answer
        print(f"{BOLD}QuantClaw ›{RESET} {result['answer']}\n")

        if result["status"] == "blocked":
            print(f"{AGENT_COLORS['security']}⛔ Request was blocked by security filter.{RESET}")


def main():
    asyncio.run(run_cli())

if __name__ == "__main__":
    main()
