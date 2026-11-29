"""twenty_four 求解器单元测试 - 表达式枚举与结果校验。"""

from core.tester import func_case, Tester
from modules.twenty_four import calc, check_valid, contains_all_numbers, find_solution, format_expr

# 需借助除法与括号才能凑成 24 的经典组合，用于检验求解器不止会做整数四则运算。
TRICKY_NUMBERS = (3, 3, 8, 8)
# 四个 1 至多凑出 4，必定无解。
NO_SOLUTION_NUMBERS = (1, 1, 1, 1)


def _all_solutions_valid(numbers) -> bool:
    solutions = find_solution(numbers)
    if not solutions:
        return False
    for expr in solutions:
        if not check_valid(expr):
            return False
        result = calc(expr)
        if result is None or abs(result - 24) >= 1e-10:
            return False
        if not contains_all_numbers(expr, numbers):
            return False
    return True


async def _test_accepts_tuple():
    try:
        return _all_solutions_valid((1, 2, 3, 4))

    except Exception:
        return False


async def _test_solves_with_division():
    try:
        return _all_solutions_valid(TRICKY_NUMBERS)

    except Exception:
        return False


async def _test_no_solution_returns_none():
    try:
        return find_solution(NO_SOLUTION_NUMBERS) is None

    except Exception:
        return False


async def _test_rejects_unary_negative():
    return not check_valid("-1+2+3+4") and not check_valid("(-1)+2+3+4")


async def _test_expression_symbols():
    expressions = [
        "1＋2×[3＋4]",
        "1＋2×【3＋4】",
        "1＋2×（3＋4）",
        "1+2*[3+4]",
        "1−2＋3×4",
        "8÷2＋3×4",
    ]
    return all(check_valid(expr) for expr in expressions) and calc("1＋2×[3＋4]") == 15


async def _test_expression_result_format():
    return (
        format_expr("1＋2×（3＋4）") == "1＋2×(3＋4)"
        and format_expr("1−2＋3×4") == "1−2＋3×4"
        and format_expr("1＋2×((3＋4）)") == "1＋2×[(3＋4)]"
        and format_expr("1＋2×3＋4") == "1＋2×3＋4"
    )


@func_case
async def test_twenty_four_solver(tester: Tester):
    """twenty_four 求解器：入参类型、解的正确性与无解判定测试"""
    await tester.test(_test_accepts_tuple, "元组入参测试")
    await tester.test(_test_solves_with_division, "含除法组合求解测试")
    await tester.test(_test_no_solution_returns_none, "无解返回 None 测试")
    await tester.test(_test_rejects_unary_negative, "24 点禁止负数字面量测试")
    await tester.test(_test_expression_symbols, "24 点表达式符号转换测试")
    await tester.test(_test_expression_result_format, "24 点错误答案结果格式测试")

    return tester


def test_twenty_four_game_state_isolated_by_sender():
    """同一群组内不同成员应拥有独立的 24 点对局状态键。"""
    from modules.twenty_four import PlayState

    class SessionInfo:
        channel_key = "group:test"
        sender_union_id = "sender-union"
        sender_id = "user-a"

    class Msg:
        session_info = SessionInfo()

    a = PlayState("twenty_four:user-a", Msg())
    SessionInfo.sender_id = "user-b"
    b = PlayState("twenty_four:user-b", Msg())

    assert a.game != b.game
