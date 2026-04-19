from aiogram.fsm.state import State, StatesGroup


class JournalState(StatesGroup):
    writing = State()


class PlanState(StatesGroup):
    planning = State()
