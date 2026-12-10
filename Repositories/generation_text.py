import random

from sqlalchemy import Float, column, func, select
from sqlalchemy.orm import Session as SessionType

from models import PrefixStringModel
from settings import Session
from transform_symbols import bytes_to_str, str_to_bytes

def get_max_prefix_length(session: SessionType) -> int:
  result: int | None = session.scalar(
    select(func.max(func.length(PrefixStringModel.pref_str)))
  )
  return 0 if result is None else result

def get_next_byte_distribution(
  session: SessionType,
  context: bytes) -> tuple[list[int], list[float]]:
  candidates: dict[bytes, int] = {}
  for b in range(38):
    candidates[context + bytes([b])] = b
  frequency = column('frequency', Float)
  stmt = select(PrefixStringModel.pref_str, frequency).where(
    PrefixStringModel.pref_str.in_(list(candidates)),
    frequency.is_not(None),
    frequency > 0
  )
  next_bytes: list[int] = []
  weights: list[float] = []
  for pref_str, freq in session.execute(stmt).all():
    next_bytes.append(candidates[bytes(pref_str)])
    weights.append(float(freq))
  return next_bytes, weights

def pick_next_byte(session: SessionType, history: bytes) -> int | None:
  longest: int = min(len(history), 13)
  for size in range(longest, -1, -1):
    context: bytes = history[(len(history) - size):]
    next_bytes, weights = get_next_byte_distribution(session, context)
    if next_bytes:
      return random.choices(next_bytes, weights=weights, k=1)[0]

def generate_continuation(session: SessionType, start: bytes,
                          count_symb: int) -> str:
  history: bytearray = bytearray(start)
  generated: bytearray = bytearray()
  for _ in range(count_symb):
    next_byte: int | None = pick_next_byte(session, bytes(history))
    if next_byte is None: break
    history.append(next_byte)
    generated.append(next_byte)
    if len(history) > 13:
      del history[:len(history) - 13]
  return bytes_to_str(bytes(generated))

def generate_text_from_console() -> None:
  count_symb: int = int(input())
  if count_symb < 0:
    print('Число генерируемых символов не может быть отрицательным.')
    return
  start_text: str = input()
  start: bytes = str_to_bytes(start_text.lower())
  with Session() as session:
    continuation: str = generate_continuation(
      session, start, count_symb
    )
  print(start_text + continuation)
