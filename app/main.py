import hashlib
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from contextlib import asynccontextmanager
from sqlalchemy import select

from app.config import settings
from app.database import async_engine, AsyncSessionLocal, Base
from app.routers import lti, student, teacher, admin, api, auth


async def _seed_demo_data():
    """Создаёт тестовых пользователей, курс и задание, если БД пуста."""
    from app.models.user import User
    from app.models.course import Course
    from app.models.assignment import Assignment, Criterion
    from app.models.group import Group

    async with AsyncSessionLocal() as session:
        # Если пользователи уже есть — ничего не делаем
        result = await session.execute(select(User).limit(1))
        if result.scalar_one_or_none():
            return

        def _hash(pw: str) -> str:
            return hashlib.sha256(pw.encode()).hexdigest()

        # --- Группы ---
        groups = [
            Group(name="221-321"),
            Group(name="221-322"),
            Group(name="221-323"),
            Group(name="211-321"),
            Group(name="211-322"),
        ]
        session.add_all(groups)
        await session.flush()

        # --- Пользователи ---
        admin_user = User(
            display_name="admin",
            full_name="Администратор",
            email="admin@mospolytech.ru",
            role="admin",
            password_hash=_hash("Admin123"),
        )
        teacher1 = User(
            display_name="teacher",
            full_name="Сидорова Мария Александровна",
            email="sidorova.ma@mospolytech.ru",
            role="teacher",
            password_hash=_hash("Teacher123"),
        )
        teacher2 = User(
            display_name="teacher2",
            full_name="Козлов Андрей Викторович",
            email="kozlov.av@mospolytech.ru",
            role="teacher",
            password_hash=_hash("Teacher123"),
        )
        students = []
        student_data = [
            ("student", "Петров Иван Сергеевич", "petrov.is@student.mospolytech.ru", 0),
            ("student2", "Иванова Анна Андреевна", "ivanova.aa@student.mospolytech.ru", 0),
            ("student3", "Смирнов Дмитрий Константинович", "smirnov.dk@student.mospolytech.ru", 1),
            ("student4", "Кузнецова Елена Владимировна", "kuznetsova.ev@student.mospolytech.ru", 1),
            ("student5", "Попов Никита Максимович", "popov.nm@student.mospolytech.ru", 2),
        ]
        for uname, fname, email, gidx in student_data:
            s = User(
                display_name=uname,
                full_name=fname,
                email=email,
                role="student",
                password_hash=_hash("Student123"),
                group_id=groups[gidx].id,
            )
            students.append(s)

        session.add_all([admin_user, teacher1, teacher2] + students)
        await session.flush()

        # --- Курс ---
        course = Course(
            external_id="ivt-2026",
            title="Информатика и вычислительная техника",
            owner_id=teacher1.id,
        )
        session.add(course)
        await session.flush()

        # ============================================================
        # Лабораторная №1: Основы Python (код + отчёт)
        # ============================================================
        lab1 = Assignment(
            course_id=course.id,
            created_by=teacher1.id,
            target_groups=[groups[0].id, groups[1].id],
            title="Лабораторная работа №1: Основы Python",
            description=(
                "Напишите программу, которая принимает на вход целое число N "
                "и выводит сумму чисел от 1 до N. Программа должна корректно "
                "обрабатывать отрицательные числа (выводить 0). "
                "Приложите отчёт в формате DOCX/PDF."
            ),
            assignment_type="code_and_report",
            max_score=100,
            max_attempts=3,
            test_cases=[
                {"input": "5", "expected_output": "15"},
                {"input": "1", "expected_output": "1"},
                {"input": "0", "expected_output": "0"},
                {"input": "-3", "expected_output": "0"},
                {"input": "100", "expected_output": "5050"},
            ],
            required_sections=[
                {"name": "Введение", "criteria": "Должно содержать цель работы и постановку задачи"},
                {"name": "Описание решения", "criteria": "Должно содержать описание алгоритма, обоснование выбора подхода и структуру программы"},
                {"name": "Результаты", "criteria": "Должны быть приведены результаты тестирования с конкретными примерами ввода/вывода"},
                {"name": "Выводы", "criteria": "Должны соответствовать поставленной цели, содержать анализ полученных результатов"},
            ],
        )
        session.add(lab1)
        await session.flush()

        criteria_lab1 = [
            Criterion(assignment_id=lab1.id, title="Корректность кода", description="Прохождение тестов (ввод/вывод)", max_points=40, category="code_correctness", sort_order=1),
            Criterion(assignment_id=lab1.id, title="Качество кода", description="Стиль, читаемость, отсутствие ошибок pylint/flake8", max_points=20, category="code_quality", sort_order=2),
            Criterion(assignment_id=lab1.id, title="Семантический анализ кода", description="Осмысленность решения, эффективность алгоритма", max_points=10, category="code_semantic", sort_order=3),
            Criterion(assignment_id=lab1.id, title="Структура отчёта", description="Наличие обязательных разделов, объём текста", max_points=15, category="report_structure", sort_order=4),
            Criterion(assignment_id=lab1.id, title="Содержание отчёта", description="Качество описания решения, корректность выводов", max_points=15, category="report_content", sort_order=5),
        ]
        session.add_all(criteria_lab1)

        # ============================================================
        # Лабораторная №2: Сортировка массива (только код)
        # ============================================================
        lab2 = Assignment(
            course_id=course.id,
            created_by=teacher1.id,
            target_groups=[groups[0].id, groups[1].id, groups[2].id],
            title="Лабораторная работа №2: Сортировка массива",
            description=(
                "Реализуйте алгоритм сортировки пузырьком. Программа принимает "
                "на вход числа через пробел и выводит их в отсортированном порядке."
            ),
            assignment_type="code",
            max_score=60,
            max_attempts=5,
            test_cases=[
                {"input": "3 1 2", "expected_output": "1 2 3"},
                {"input": "5 4 3 2 1", "expected_output": "1 2 3 4 5"},
                {"input": "1", "expected_output": "1"},
                {"input": "1 1 1", "expected_output": "1 1 1"},
                {"input": "10 -5 3 0", "expected_output": "-5 0 3 10"},
            ],
        )
        session.add(lab2)
        await session.flush()

        criteria_lab2 = [
            Criterion(assignment_id=lab2.id, title="Корректность кода", description="Прохождение всех тестов", max_points=30, category="code_correctness", sort_order=1),
            Criterion(assignment_id=lab2.id, title="Качество кода", description="Стиль, PEP 8, читаемость", max_points=15, category="code_quality", sort_order=2),
            Criterion(assignment_id=lab2.id, title="Семантический анализ", description="Используется именно пузырьковая сортировка, а не встроенная sort()", max_points=15, category="code_semantic", sort_order=3),
        ]
        session.add_all(criteria_lab2)

        # ============================================================
        # Лабораторная №3: Анализ данных (только отчёт)
        # ============================================================
        lab3 = Assignment(
            course_id=course.id,
            created_by=teacher1.id,
            target_groups=[groups[0].id],
            title="Лабораторная работа №3: Анализ данных",
            description=(
                "Проведите анализ предложенного набора данных. "
                "Постройте графики, рассчитайте статистические показатели. "
                "Оформите результаты в виде отчёта."
            ),
            assignment_type="report",
            max_score=50,
            max_attempts=2,
            required_sections=[
                {"name": "Введение", "criteria": "Цель анализа и описание набора данных"},
                {"name": "Методология", "criteria": "Описание использованных методов и инструментов"},
                {"name": "Результаты", "criteria": "Графики, таблицы, статистические показатели"},
                {"name": "Выводы", "criteria": "Интерпретация результатов, практическая значимость"},
            ],
        )
        session.add(lab3)
        await session.flush()

        criteria_lab3 = [
            Criterion(assignment_id=lab3.id, title="Структура отчёта", description="Наличие всех обязательных разделов", max_points=20, category="report_structure", sort_order=1),
            Criterion(assignment_id=lab3.id, title="Содержание отчёта", description="Глубина анализа, корректность выводов", max_points=30, category="report_content", sort_order=2),
        ]
        session.add_all(criteria_lab3)

        # ============================================================
        # Лабораторная №4: Работа с файлами (код + отчёт, teacher2)
        # ============================================================
        lab4 = Assignment(
            course_id=course.id,
            created_by=teacher2.id,
            target_groups=[groups[0].id, groups[1].id],
            title="Лабораторная работа №4: Работа с файлами",
            description=(
                "Напишите программу, которая читает текстовый файл, считает количество "
                "строк, слов и символов, и выводит результат. "
                "Входные данные: первая строка — имя файла (для тестов — текст подаётся в stdin). "
                "Приложите отчёт."
            ),
            assignment_type="code_and_report",
            max_score=80,
            max_attempts=3,
            test_cases=[
                {"input": "hello world", "expected_output": "1 2 11"},
                {"input": "line1\nline2\nline3", "expected_output": "3 3 17"},
                {"input": "", "expected_output": "0 0 0"},
            ],
            required_sections=[
                {"name": "Введение", "criteria": None},
                {"name": "Описание решения", "criteria": "Описание логики подсчёта строк/слов/символов"},
                {"name": "Результаты", "criteria": None},
                {"name": "Выводы", "criteria": None},
            ],
        )
        session.add(lab4)
        await session.flush()

        criteria_lab4 = [
            Criterion(assignment_id=lab4.id, title="Корректность кода", description="Прохождение тестов", max_points=30, category="code_correctness", sort_order=1),
            Criterion(assignment_id=lab4.id, title="Качество кода", description="Стиль и читаемость", max_points=15, category="code_quality", sort_order=2),
            Criterion(assignment_id=lab4.id, title="Семантика кода", description="Обработка краевых случаев (пустой файл, юникод)", max_points=10, category="code_semantic", sort_order=3),
            Criterion(assignment_id=lab4.id, title="Структура отчёта", description="Обязательные разделы", max_points=10, category="report_structure", sort_order=4),
            Criterion(assignment_id=lab4.id, title="Содержание отчёта", description="Описание решения", max_points=15, category="report_content", sort_order=5),
        ]
        session.add_all(criteria_lab4)

        await session.commit()


async def _seed_lti_config():
    """Создаёт LTI-конфигурацию из .env, если таблица пуста."""
    from app.models.lti import LtiConfig

    if not settings.LTI_ISSUER or not settings.LTI_CLIENT_ID:
        return

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(LtiConfig).limit(1))
        if result.scalar_one_or_none():
            return

        private_key = ""
        public_key = ""
        pk_path = Path(settings.LTI_PRIVATE_KEY_PATH)
        pub_path = Path(settings.LTI_PUBLIC_KEY_PATH)
        if pk_path.exists():
            private_key = pk_path.read_text()
        if pub_path.exists():
            public_key = pub_path.read_text()

        config = LtiConfig(
            issuer=settings.LTI_ISSUER,
            client_id=settings.LTI_CLIENT_ID,
            auth_login_url=settings.LTI_AUTH_LOGIN_URL,
            auth_token_url=settings.LTI_AUTH_TOKEN_URL,
            key_set_url=settings.LTI_KEY_SET_URL,
            deployment_id=settings.LTI_DEPLOYMENT_ID,
            private_key=private_key,
            public_key=public_key,
        )
        session.add(config)
        await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Импорт всех моделей для create_all
    import app.models.group  # noqa: F401

    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    await _seed_demo_data()
    await _seed_lti_config()

    yield


app = FastAPI(title="LabAssistant", version="1.0.0", lifespan=lifespan)

app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

app.include_router(auth.router)
app.include_router(lti.router)
app.include_router(student.router)
app.include_router(teacher.router)
app.include_router(admin.router)
app.include_router(api.router)


@app.get("/")
async def root(request: Request):
    user = request.session.get("user")
    if user:
        role = user.get("role", "student")
        if role == "teacher":
            return RedirectResponse("/teacher/assignments", status_code=303)
        elif role == "admin":
            return RedirectResponse("/admin/", status_code=303)
        else:
            return RedirectResponse("/student/assignments", status_code=303)
    return RedirectResponse("/login", status_code=303)
