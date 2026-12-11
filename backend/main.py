"""
main.py

Entry point for the Voice-Controlled AI Agent.

Run:
    python main.py                 # voice mode (microphone, wake word)
    python main.py --text          # text mode  (keyboard)
    python main.py --text --debug  # text mode with verbose logging
"""

import argparse
import time

from rich.console import Console
from rich.panel   import Panel
from rich.prompt  import Prompt
from rich.text    import Text

# ── Bootstrap ─────────────────────────────────────────────────────────────────
# Validate config before importing anything that uses it
from config import settings
settings.validate()

from agent.brain    import Brain
from agent import proactive
from actions import confirmation
from speech.listener import (
    MicrophoneError,
    available_input_devices,
    engine_name,
    prepare_listener,
    record_audio,
    speech_started_at,
    transcribe,
)
from speech.speaker  import speak, take_barge_in_audio
from speech.wake     import is_sleep_command, match_wake_phrase, wake_hint
from utils.helpers   import truncate
from utils.keyboard_input import AnyEvent, KeyboardReader
from utils.logger    import logger

# ── Rich console (pretty terminal output) ─────────────────────────────────────
console = Console()

BANNER = """
 ██╗   ██╗ ██████╗ ██╗ ██████╗███████╗     █████╗  ██████╗ ███████╗███╗   ██╗████████╗
 ██║   ██║██╔═══██╗██║██╔════╝██╔════╝    ██╔══██╗██╔════╝ ██╔════╝████╗  ██║╚══██╔══╝
 ██║   ██║██║   ██║██║██║     █████╗      ███████║██║  ███╗█████╗  ██╔██╗ ██║   ██║
 ╚██╗ ██╔╝██║   ██║██║██║     ██╔══╝      ██╔══██║██║   ██║██╔══╝  ██║╚██╗██║   ██║
  ╚████╔╝ ╚██████╔╝██║╚██████╗███████╗    ██║  ██║╚██████╔╝███████╗██║ ╚████║   ██║
   ╚═══╝   ╚═════╝ ╚═╝ ╚═════╝╚══════╝    ╚═╝  ╚═╝ ╚═════╝ ╚══════╝╚═╝  ╚═══╝   ╚═╝
"""

HELP_TEXT = """
[bold cyan]Commands:[/bold cyan]
  [green]"Hey Agent, …"[/green]          — wake me in voice mode (then talk freely for a while)
  [green]Enter[/green] / [green]type a command[/green]  — wake me from the keyboard, or type instead of speaking
    e.g. "play lo-fi music on YouTube", "find remote Python jobs and score them against my CV",
         "check my unread emails", "reply to email 2 saying I'll join", "what's on my calendar today",
         "remind me in 20 minutes to call Ali", "summarise report.pdf", "translate 'thank you' to Urdu",
         "add buy groceries to my to-do list", "give me my briefing"
  [green]yes / cancel[/green]             — confirm or cancel sending an email, form, invite, or deletion
  [green]"go to sleep"[/green]            — stop listening until the wake word
  Just start talking while I speak to interrupt me.
  [yellow]reset[/yellow]                   — clear conversation history
  [yellow]quit[/yellow] / [yellow]exit[/yellow]            — stop the agent
  [yellow]Ctrl+C[/yellow]                   — stop voice mode
"""


def _say(text: str, text_mode: bool, language: str = "en") -> bool:
    """Speak; return True if the user interrupted."""
    if language == "en":
        return speak(text, force=not text_mode) is True
    return speak(text, force=not text_mode, language=language) is True


def _start_keyboard() -> KeyboardReader | None:
    """In voice mode, let Enter wake the agent and typed lines act as commands."""
    if not settings.KEYBOARD_WAKE:
        return None
    return KeyboardReader().start()


def _show_tool_outputs(brain) -> None:
    for name, output in getattr(brain, "last_tool_outputs", []) or []:
        console.print(
            Panel(Text(truncate(output, 2500)), title=f"🔧 {name}", border_style="blue", padding=(0, 1))
        )


# ── Main Loop ─────────────────────────────────────────────────────────────────

def main(text_mode: bool = False) -> None:
    """
    Run the agent in a continuous listen → think → act → reply loop.

    Args:
        text_mode: If True, read input from keyboard instead of microphone.
    """
    console.print(f"[bold magenta]{BANNER}[/bold magenta]")
    console.print(
        Panel(
            HELP_TEXT,
            title="[bold]🎙️ Voice Agent[/bold]",
            border_style="cyan",
        )
    )

    wake_enabled = settings.WAKE_WORD_ENABLED and not text_mode
    wake_phrase = settings.WAKE_WORDS[0].title() if settings.WAKE_WORDS else "Agent"
    mode_label = "[yellow]TEXT MODE[/yellow]" if text_mode else "[green]VOICE MODE[/green]"
    console.print(f"  Mode : {mode_label}")
    console.print(f"  LLM  : [cyan]{settings.LLM_PROVIDER} / {settings.LLM_MODEL} (tool calling)[/cyan]")
    console.print(f"  STT  : [cyan]{settings.STT_ENGINE} ({settings.WHISPER_MODEL})[/cyan]")
    tts_status = settings.TTS_ENGINE if settings.TTS_ENABLED or not text_mode else "replies muted"
    console.print(f"  TTS  : [cyan]{tts_status}[/cyan]")
    if wake_enabled:
        console.print(f"  Wake : [cyan]say “{wake_phrase}”[/cyan]")
    console.print()

    def on_notify(message: str) -> None:
        # Text mode: announce immediately. Voice mode: the loop speaks it.
        if text_mode:
            console.print(Panel(Text(message), title="🔔 Notification", border_style="magenta"))
            speak(message, force=False, interruptible=False)

    proactive.start(on_notify)

    greeting = f"Hello, {settings.ASSISTANT_NAME}, how may I help you?"
    console.print(f"[bold cyan]{greeting}[/bold cyan]\n")
    speak(greeting, force=True)

    brain = Brain()

    if not text_mode:
        try:
            with console.status(
                "[bold yellow]Loading speech model (first run may download it)…[/bold yellow]",
                spinner="dots",
            ):
                prepare_listener()
            console.print(f"  [dim]Speech recognition: {engine_name()}[/dim]\n")
        except Exception as exc:
            logger.exception(f"[main] Could not load speech model: {exc}")
            console.print(f"[bold red]⚠ Could not load speech model:[/bold red] {exc}")
            return

    awake_until = 0.0 if wake_enabled else float("inf")
    pending_prefix = None
    last_prompt: str | None = None
    keyboard = None if text_mode else _start_keyboard()
    wake_keys = ", press Enter, or type a command" if keyboard is not None else ""
    if keyboard is not None:
        console.print(
            "  [dim]Tip: press [bold]Enter[/bold] to wake me, or type a command "
            "and press Enter instead of speaking.[/dim]\n"
        )

    while True:
        try:
            # ── Proactive notifications & job alerts ───────────────────────────
            announcements = proactive.drain()
            alerts = proactive.run_pending_job_checks()
            if text_mode:
                announcements = []          # already announced by on_notify
            for message in announcements + alerts:
                console.print(Panel(Text(message), title="🔔 Notification", border_style="magenta"))
                _say(message, text_mode)

            # ── Get user input ─────────────────────────────────────────────────
            typed = keyboard.get() if keyboard is not None else None
            if text_mode:
                user_input = Prompt.ask("[bold cyan]You[/bold cyan]").strip()
            elif typed is not None:
                # Keyboard in voice mode: Enter wakes me, text is a command.
                user_input = typed.strip()
                if not user_input:
                    if wake_enabled:
                        awake_until = time.monotonic() + settings.WAKE_FOLLOWUP_SECONDS
                        last_prompt = None
                        console.print("  [bold green]👂 Awake — I'm listening.[/bold green]")
                        if _say("Yes?", text_mode):
                            pending_prefix = take_barge_in_audio()
                    continue
                console.print(f"  [bold]You typed:[/bold] {user_input}\n")
            else:
                awake = (
                    time.monotonic() < awake_until
                    or confirmation.has_pending()
                    or pending_prefix is not None
                )
                prompt = "🎙  Listening…" if awake else f"💤 Say “{wake_phrase}”{wake_keys} to wake me…"
                if prompt != last_prompt:
                    console.print(f"  [{'bold green' if awake else 'dim'}]{prompt}[/]")
                    last_prompt = prompt
                prefix, pending_prefix = pending_prefix, None
                try:
                    audio = record_audio(
                        prefix=prefix,
                        stop_event=AnyEvent(proactive.event, keyboard.event if keyboard else None),
                    )
                except MicrophoneError as exc:
                    console.print(f"[bold red]⚠ Microphone error:[/bold red] {exc}")
                    devices = available_input_devices()
                    if devices:
                        console.print("[bold]Available microphone inputs:[/bold]")
                        for device in devices:
                            console.print(f"  {device}")
                        console.print(
                            "Set [yellow]MICROPHONE_DEVICE[/yellow] in .env "
                            "to the ID of the microphone you use."
                        )
                    return

                if audio.size == 0:
                    continue

                with console.status("[bold yellow]Transcribing…[/bold yellow]", spinner="dots"):
                    # While asleep, bias recognition toward the wake phrase.
                    user_input = transcribe(
                        audio, hint=None if awake or not wake_enabled else wake_hint()
                    )

                if not user_input:
                    continue

                # Judge by when you *started* speaking, so a long answer that
                # runs past the follow-up window isn't dropped as chatter.
                awake = speech_started_at() < awake_until or confirmation.has_pending() or prefix is not None
                matched, remainder = match_wake_phrase(user_input) if wake_enabled else (False, "")
                if wake_enabled and not awake:
                    if not matched:
                        console.print(
                            f"  [dim](heard “{user_input}” — say “{wake_phrase}”{wake_keys})[/dim]"
                        )
                        continue
                    if not remainder:
                        console.print(f"  [bold]You said:[/bold] {user_input}")
                        last_prompt = None
                        awake_until = time.monotonic() + settings.WAKE_FOLLOWUP_SECONDS
                        if _say("Yes?", text_mode):
                            pending_prefix = take_barge_in_audio()
                        continue
                if matched and remainder:
                    user_input = remainder

                console.print(f"  [bold]You said:[/bold] {user_input}\n")

            # ── Special commands ───────────────────────────────────────────────
            if not user_input:
                continue

            lower = user_input.lower().strip(" .!?")

            if lower in {"quit", "exit", "bye", "goodbye"}:
                console.print("\n[bold magenta]Goodbye! 👋[/bold magenta]\n")
                speak("Goodbye!", force=not text_mode)
                break

            if lower == "reset":
                brain.reset()
                console.print("[dim]  Conversation history cleared.[/dim]\n")
                continue

            if lower in {"help", "?"}:
                console.print(Panel(HELP_TEXT, border_style="cyan"))
                continue

            if wake_enabled and not confirmation.has_pending() and is_sleep_command(user_input):
                awake_until = 0.0
                last_prompt = None
                message = f"Okay. Say {wake_phrase} when you need me."
                console.print(f"[dim]  {message}[/dim]\n")
                _say(message, text_mode)
                continue

            # ── Process with brain ─────────────────────────────────────────────
            with console.status("[bold yellow]🤔 Working…[/bold yellow]", spinner="dots"):
                reply = brain.process(user_input)

            # ── Display ────────────────────────────────────────────────────────
            _show_tool_outputs(brain)
            console.print(
                Panel(
                    Text(reply),
                    title="[bold]🤖 Agent[/bold]",
                    border_style="green",
                    padding=(0, 1),
                )
            )
            console.print()

            # ── Speak (short spoken version, then any translations) ────────────
            spoken = getattr(brain, "last_speech", "") or reply
            interrupted = _say(spoken, text_mode)
            if not interrupted:
                for extra_text, language in getattr(brain, "last_speech_extra", []) or []:
                    interrupted = _say(extra_text, text_mode, language)
                    if interrupted:
                        break
            if interrupted and not text_mode:
                pending_prefix = take_barge_in_audio()
            if wake_enabled:
                awake_until = time.monotonic() + settings.WAKE_FOLLOWUP_SECONDS
            last_prompt = None

        except KeyboardInterrupt:
            console.print("\n\n[bold magenta]Voice agent stopped.[/bold magenta]\n")
            break
        except Exception as exc:
            logger.exception(f"[main] Unexpected error: {exc}")
            console.print(f"[bold red]⚠ Error:[/bold red] {exc}\n")
            continue

    proactive.stop()


# ── CLI entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Voice-Controlled AI Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py              # microphone (voice) mode
  python main.py --text       # keyboard (text) mode
        """,
    )
    parser.add_argument(
        "--text",
        action="store_true",
        help="Use keyboard input instead of the microphone (useful for testing).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Set log level to DEBUG for verbose output.",
    )
    args = parser.parse_args()

    if args.debug:
        import logging
        logging.basicConfig(level=logging.DEBUG)

    main(text_mode=args.text)
