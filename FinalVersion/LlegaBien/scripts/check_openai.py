"""Prueba manual opcional: UNA solicitud mínima, sin imprimir credenciales."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.ai_assistant import Assistant, AssistantError


if __name__ == "__main__":
    assistant = Assistant()
    try:
        result = assistant.check_connection()
        print(result.text)
        print("Modelo:", assistant.config.model)
    except AssistantError as error:
        print(str(error))
        sys.exit(1)
