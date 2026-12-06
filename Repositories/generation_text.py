import random

from sqlalchemy import Float, column, func, select
from sqlalchemy.orm import Session as OrmSession

from models import PrefixStringModel
from settings import Session as SessionMaker
from transform_symbols import bytes_to_str, lst_byte_to_symb, str_to_bytes


# Число байтов, которые умеет превращать обратно в символы transform_symbols.bytes_to_str
# (русские буквы, пробел и знаки препинания). Байты 0xFE (перевод строки) и 0xFF
# (неизвестный символ) в сгенерированный текст не попадают.
COUNT_OF_SYMBOLS: int = len(lst_byte_to_symb)


def get_max_prefix_length(session: OrmSession) -> int:
  '''Длина самой длинной префиксной строки в таблице (то есть порядок цепи Маркова + 1).
  Запрос просматривает всю таблицу, поэтому на очень больших таблицах он выполняется
  заметно долго - его делают один раз за запуск.'''
  result: int | None = session.scalar(
    select(func.max(func.length(PrefixStringModel.pref_str))))
  return 0 if result is None else result


def get_next_byte_distribution(session: OrmSession,
                               context: bytes) -> tuple[list[int], list[float]]:
  '''Возвращает возможные следующие байты после контекста и их частоты.
  Префиксные строки, начинающиеся с контекста и длиннее его ровно на 1 байт,
  отличаются от контекста только последним байтом, поэтому искомые строки
  перебираем по первичному ключу (не более COUNT_OF_SYMBOLS значений).'''
  candidates: dict[bytes, int] = {
    context + bytes((next_byte,)): next_byte
    for next_byte in range(COUNT_OF_SYMBOLS)
  }
  frequency = column('frequency', Float)
  statement = select(PrefixStringModel.pref_str, frequency).where(
    PrefixStringModel.pref_str.in_(list(candidates)),
    frequency.is_not(None),
    frequency > 0)

  next_bytes: list[int] = []
  weights: list[float] = []
  for pref_str, freq in session.execute(statement).all():
    next_bytes.append(candidates[bytes(pref_str)])
    weights.append(float(freq))
  return next_bytes, weights


def pick_next_byte(session: OrmSession, history: bytes,
                   max_context_length: int) -> int | None:
  '''Выбирает следующий байт случайно с вероятностью, пропорциональной частоте.
  Сначала берётся самый длинный контекст (последние max_context_length байтов текста).
  Если такого контекста нет в таблице, контекст укорачивается с начала
  (откат к цепи Маркова меньшего порядка), вплоть до пустого.
  Возвращает None, если в таблице вообще нет подходящих строк.'''
  longest: int = min(len(history), max_context_length)
  for size in range(longest, -1, -1):
    context: bytes = history[len(history) - size:]
    next_bytes, weights = get_next_byte_distribution(session, context)
    if next_bytes:
      return random.choices(next_bytes, weights=weights, k=1)[0]
  return None


def generate_continuation(session: OrmSession, start: bytes,
                          count_symbols: int, max_prefix_length: int) -> str:
  '''Генерирует продолжение для начального текста (в байтовом представлении).'''
  max_context_length: int = max(max_prefix_length - 1, 0)
  history: bytearray = bytearray(start)
  generated: bytearray = bytearray()
  for _ in range(count_symbols):
    next_byte: int | None = pick_next_byte(session, bytes(history), max_context_length)
    if next_byte is None:
      break
    history.append(next_byte)
    generated.append(next_byte)
    # Длинную историю хранить незачем: нужны только последние байты.
    if len(history) > max_context_length:
      del history[:len(history) - max_context_length]
  return bytes_to_str(bytes(generated))


def generate_text_from_console(max_prefix_length: int | None = None) -> None:
  '''Читает из консоли число генерируемых символов и начальный текст,
  на следующей строке выводит начальный текст вместе с продолжением.

  Ввод: либо две строки (сначала число, затем текст), либо одна строка
  вида «число текст». Регистр букв не важен.
  max_prefix_length - длина самой длинной префиксной строки в таблице;
  если не задана, определяется запросом к БД.'''
  first_line: str = input().strip()
  count_text, _, inline_text = first_line.partition(' ')
  try:
    count_symbols: int = int(count_text)
  except ValueError:
    print('Первым нужно ввести целое число генерируемых символов.')
    return
  if count_symbols < 0:
    print('Число генерируемых символов не может быть отрицательным.')
    return
  start_text: str = inline_text if inline_text else input()

  start: bytes = str_to_bytes(start_text.lower())
  with SessionMaker() as session:
    if max_prefix_length is None:
      max_prefix_length = get_max_prefix_length(session)
    continuation: str = generate_continuation(
      session, start, count_symbols, max_prefix_length)
  print(start_text + continuation)