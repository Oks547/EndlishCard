import os
import random

import psycopg
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# ===================================================
# НАСТРОЙКА СТРАНИЦЫ
# ===================================================
st.set_page_config(
    page_title="EnglishCard - Изучение английского",
    page_icon="📖",
    layout="wide"
)

# ===================================================
# РАБОТА С БАЗОЙ ДАННЫХ
# ===================================================

def get_db_connection():
    return psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD")
    )

def init_database():
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username VARCHAR(50) UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS words (
            id SERIAL PRIMARY KEY,
            russian_word VARCHAR(100) NOT NULL,
            english_word VARCHAR(100) NOT NULL,
            is_base BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_words (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            word_id INTEGER REFERENCES words(id) ON DELETE CASCADE,
            correct_answers INTEGER DEFAULT 0,
            total_attempts INTEGER DEFAULT 0,
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, word_id)
        )
    """)

    base_words = [
        ("красный", "red"),
        ("синий", "blue"),
        ("зеленый", "green"),
        ("желтый", "yellow"),
        ("черный", "black"),
        ("белый", "white"),
        ("я", "I"),
        ("ты", "you"),
        ("он", "he"),
        ("она", "she")
    ]

    for russian, english in base_words:
        cur.execute("""
            INSERT INTO words (russian_word, english_word, is_base)
            SELECT %s, %s, TRUE
            WHERE NOT EXISTS (
                SELECT 1 FROM words WHERE russian_word = %s AND english_word = %s
            )
        """, (russian, english, russian, english))

    conn.commit()
    cur.close()
    conn.close()

def login_user(username):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE username = %s", (username,))
    user = cur.fetchone()

    if user:
        user_id = user[0]
    else:
        cur.execute("INSERT INTO users (username) VALUES (%s) RETURNING id", (username,))
        user_id = cur.fetchone()[0]
        conn.commit()

    cur.close()
    conn.close()
    return user_id

def get_user_words(user_id):
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT w.id, w.russian_word, w.english_word, w.is_base
        FROM words w
        LEFT JOIN user_words uw ON w.id = uw.word_id AND uw.user_id = %s
        WHERE w.is_base =TRUE OR uw.user_id IS NOT NULL 
    """, (user_id,))

    words = cur.fetchall()
    cur.close()
    conn.close()

    return [
        {
            "id": row[0],
            "russian_word": row[1],
            "english_word": row[2],
            "is_base": row[3]
        }
        for row in words
    ]


def add_personal_word(user_id, russian_word, english_word):
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("SELECT id FROM words WHERE russian_word = %s AND english_word = %s", (russian_word, english_word))
        word = cur.fetchone()

        if word:
            word_id = word[0]
        else:
            cur.execute("INSERT INTO words (russian_word, english_word, is_base) VALUES (%s, %s, FALSE) RETURNING id", (russian_word, english_word))
            word_id = cur.fetchone()[0]

        cur.execute("INSERT INTO user_words (user_id, word_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (user_id, word_id))
        conn.commit()
        cur.close()
        conn.close()
        return True
    except Exception as e:
        st.error(f"Ошибка: {e}")
        return False

# ===================================================
# ИНТЕРФЕЙС
# ===================================================

def render_sidebar():
    with st.sidebar:
        st.header("👤 Авторизация")

        if 'user_id' not in st.session_state:
            st.session_state.user_id = None
            st.session_state.username = None

        if st.session_state.user_id is None:
            username = st.text_input("Введите ваше имя:")
            if st.button("Войти"):
                if username:
                    user_id = login_user(username)
                    st.session_state.user_id = user_id
                    st.session_state.username = username
                    st.rerun()
                else:
                    st.warning("Введите имя!")
        else:
            st.success(f"Привет, {st.session_state.username}! 👋")
            if st.button("Выйти"):
                st.session_state.user_id = None
                st.session_state.username = None
                st.rerun()

def generate_new_question(words):
    """Генерирует новое слово и фиксирует варианты ответов"""
    word = random.choice(words)
    st.session_state.current_word = word
    st.session_state.answered = False
    st.session_state.feedback = None
    st.session_state.attempt_done = False

    if 'try_count' not in st.session_state:
        st.session_state.try_count = 0
    else:
        st.session_state.try_count += 1

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT english_word FROM words WHERE id != %s ORDER BY RANDOM() LIMIT 3", (word['id'],))
    wrong = [row[0] for row in cur.fetchall()]
    cur.close()
    conn.close()

    answers = [word['english_word']] + wrong
    while len(answers) < 4:
        answers.append("слово")
    random.shuffle(answers)

    st.session_state.current_answers = answers

def render_study_tab(words):
    st.header("📖 Изучаем слова")

    if not words:
        st.info("Добавьте слова в словарь!")
        return

    # Генерация вопроса вынесена из цикла отрисовки
    if 'current_word' not in st.session_state:
        generate_new_question(words)

    word = st.session_state.current_word
    answers = st.session_state.current_answers

    st.subheader(f"Слово: {word['russian_word']}")
    st.write("Как будет по-английски?")

    cols = st.columns(2)
    for i, ans in enumerate(answers):
        with cols[i % 2]:
            if st.button(
                    ans,
                    key=f"btn_{word['id']}_{i}_{st.session_state.try_count}",
                    disabled=st.session_state.attempt_done
            ):
                if ans == word['english_word']:
                    st.session_state.feedback = "✅ Правильно! Молодец!"
                else:
                    st.session_state.feedback = (
                        f"❌ Неправильно!\nПравильный ответ: {word['english_word']}"
                    )
                st.session_state.answered = True
                st.session_state.attempt_done = True

    if st.session_state.feedback:
        if "✅" in st.session_state.feedback:
            st.success(st.session_state.feedback)
        else:
            st.error(st.session_state.feedback)

    if st.session_state.answered:
        if st.button("Следующее слово ➡️"):
            generate_new_question(words)
            st.rerun()

def render_add_word_tab():
    st.header("📝 Добавить слово")

    with st.form("add_form"):
        rus = st.text_input("Русское слово:")
        eng = st.text_input("Английский перевод:")
        submitted = st.form_submit_button("Добавить")

        if submitted:
            if rus and eng:
                # Очищаем от лишних пробелов и приводим к нижнему регистру
                if add_personal_word(st.session_state.user_id, rus.strip().lower(), eng.strip().lower()):
                    st.success(f"✅ '{rus} → {eng}' добавлено!")
                else:
                    st.error("❌ Ошибка добавления")
            else:
                st.warning("Заполните оба поля!")

def render_delete_word_tab(words):
    st.header("🗑️ Удалить слово")

    # Фильтруем базовые слова
    custom_words = [w for w in words if not w["is_base"]]

    if not custom_words:
        st.info("У вас пока нет добавленных слов для удаления. Базовые слова удалить нельзя.")
        return

    options = {f"{w['russian_word']} → {w['english_word']}": w['id'] for w in custom_words}
    choice = st.selectbox("Выберите слово:", list(options.keys()))

    if st.button("Удалить"):
        word_id = options[choice]
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM user_words WHERE user_id = %s AND word_id = %s", (st.session_state.user_id, word_id))
        conn.commit()
        cur.close()
        conn.close()
        st.success("✅ Слово удалено!")
        st.rerun()

# ===================================================
# ГЛАВНАЯ ФУНКЦИЯ
# ===================================================

def main():
    st.title("🎓 EnglishCard")
    st.title("✨Изучай английский с удовольствием!")

    init_database()

    if 'user_id' not in st.session_state:
        st.session_state.user_id = None
        st.session_state.username = None

    render_sidebar()

    if st.session_state.user_id:
        words = get_user_words(st.session_state.user_id)
        tab1, tab2, tab3 = st.tabs(["📖 Изучение", "📝 Добавить слово", "🗑️ Удалить слово"])

        with tab1:
            render_study_tab(words)
        with tab2:
            render_add_word_tab()
        with tab3:
            render_delete_word_tab(words)
    else:
        st.info("👋 Привет! Давай сделаем английский твоей суперсилой!💪😎")

if __name__ == "__main__":
    main()
