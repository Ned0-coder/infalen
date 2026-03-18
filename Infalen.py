import streamlit as st
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import WebDriverException
import time
import json
import requests
import os
import tempfile
from datetime import datetime
import subprocess
import sys


def check_chrome_driver():
    """Проверяет наличие Chrome и ChromeDriver"""
    issues = []

    # Проверяем Chrome
    try:
        chrome_version = subprocess.check_output(['google-chrome', '--version']).decode()
        st.write(f"✅ Chrome: {chrome_version.strip()}")
    except:
        try:
            chrome_version = subprocess.check_output(['chromium', '--version']).decode()
            st.write(f"✅ Chromium: {chrome_version.strip()}")
        except:
            issues.append("Chrome/Chromium не найден")

    # Проверяем ChromeDriver
    try:
        driver_version = subprocess.check_output(['chromedriver', '--version']).decode()
        st.write(f"✅ ChromeDriver: {driver_version.strip()}")
    except:
        issues.append("ChromeDriver не найден")

    return issues


def get_yandex_data(url, progress_placeholder, status_placeholder):
    """
    Получает данные через API Яндекса используя сессию Selenium
    """
    status_placeholder.text("Запускаем браузер...")
    progress_placeholder.progress(10)

    driver = None

    try:
        # Настройки Chrome для максимальной совместимости
        options = Options()

        # Обязательные аргументы для работы на сервере
        options.add_argument('--headless=new')  # Новый режим headless
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-gpu')
        options.add_argument('--disable-web-security')
        options.add_argument('--disable-features=VizDisplayCompositor')
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--disable-extensions')
        options.add_argument('--disable-logging')
        options.add_argument('--log-level=3')  # Только критичные ошибки
        options.add_argument('--silent')
        options.add_argument('--window-size=1920x1080')
        options.add_argument(
            '--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

        # Экспериментальные опции
        options.add_experimental_option("excludeSwitches", ["enable-automation", "enable-logging"])
        options.add_experimental_option('useAutomationExtension', False)

        # Пытаемся найти Chrome в разных местах
        chrome_paths = [
            '/usr/bin/google-chrome',
            '/usr/bin/chromium',
            '/usr/bin/chromium-browser',
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',  # для Mac
            'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'  # для Windows
        ]

        for path in chrome_paths:
            if os.path.exists(path):
                options.binary_location = path
                break

        status_placeholder.text("Запускаем браузер...")
        progress_placeholder.progress(15)

        # Создаем драйвер с увеличенным таймаутом
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(30)

        status_placeholder.text(f"Открываем страницу...")
        progress_placeholder.progress(20)

        try:
            driver.get(url)
        except Exception as e:
            status_placeholder.text(f"Ошибка при загрузке страницы: {str(e)[:50]}...")
            # Пробуем еще раз
            time.sleep(2)
            driver.get(url)

        status_placeholder.text("Ждем загрузки страницы...")
        progress_placeholder.progress(25)

        # Ждем появления body
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.TAG_NAME, "body"))
        )

        # Даем время на загрузку данных
        for i in range(10):
            time.sleep(1)
            progress_placeholder.progress(25 + i * 2)
            status_placeholder.text(f"Загружаем данные... {i + 1}/10 сек")

        # Получаем куки
        selenium_cookies = driver.get_cookies()
        status_placeholder.text(f"Получено {len(selenium_cookies)} кук")
        progress_placeholder.progress(50)

        # Создаем сессию
        session = requests.Session()
        for cookie in selenium_cookies:
            session.cookies.set(cookie['name'], cookie['value'], domain=cookie.get('domain', ''))

        session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
            'Referer': url,
            'Origin': 'https://education.yandex.ru',
            'Connection': 'keep-alive',
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache'
        })

        # Извлекаем ID из URL
        collection_id = None
        if '/variants/' in url:
            collection_id = url.split('/variants/')[1].split('/')[0]
            api_type = "variants"
        elif '/collections/' in url:
            collection_id = url.split('/collections/')[1].split('/')[0]
            api_type = "collections"
        else:
            status_placeholder.text("Ошибка: не удалось определить тип URL")
            return None

        status_placeholder.text("Получаем CSRF токен...")
        progress_placeholder.progress(60)

        # Пробуем разные методы получения CSRF
        csrf_token = None

        # Метод 1: через специальный endpoint
        try:
            csrf_response = session.get(
                "https://education.yandex.ru/api/v5/get-csrf-token",
                timeout=10,
                headers={'Referer': url}
            )

            if csrf_response.status_code == 200:
                data = csrf_response.json()
                if 'token' in data:
                    csrf_token = data['token']
                elif 'csrf_token' in data:
                    csrf_token = data['csrf_token']
            elif 'x-csrf-token' in csrf_response.headers:
                csrf_token = csrf_response.headers['x-csrf-token']
        except:
            pass

        # Метод 2: пробуем получить из кук
        if not csrf_token:
            for cookie in selenium_cookies:
                if 'csrf' in cookie['name'].lower():
                    csrf_token = cookie['value']
                    break

        # Метод 3: пробуем через JavaScript
        if not csrf_token:
            try:
                csrf_token = driver.execute_script("""
                    return localStorage.getItem('csrf_token') || 
                           localStorage.getItem('x-csrf-token') ||
                           sessionStorage.getItem('csrf_token');
                """)
            except:
                pass

        if csrf_token:
            session.headers['x-csrf-token'] = csrf_token
            session.headers['X-CSRF-TOKEN'] = csrf_token
            status_placeholder.text("CSRF токен получен")

        status_placeholder.text("Выполняем запрос к API...")
        progress_placeholder.progress(70)

        # Запрос к API
        api_url = "https://education.yandex.ru/api/v5/gpttr"

        if api_type == "variants":
            payload = [{
                "type": "public_get_variant_request_item",
                "variant_id": collection_id,
                "params": {
                    "subject_id": "ac7328ca-dd3d-4bea-8566-9c3177273a57"
                }
            }]
        else:
            payload = [{
                "type": "public_get_collection_request_item",
                "collection_id": collection_id,
                "params": {
                    "subject_id": "ac7328ca-dd3d-4bea-8566-9c3177273a57"
                }
            }]

        # Пробуем несколько раз в случае неудачи
        max_retries = 3
        api_data = None

        for attempt in range(max_retries):
            try:
                status_placeholder.text(f"Попытка {attempt + 1}/{max_retries}...")

                api_response = session.post(
                    api_url,
                    json=payload,
                    timeout=20,
                    headers={
                        'Content-Type': 'application/json',
                        'Accept': 'application/json'
                    }
                )

                status_placeholder.text(f"Статус API: {api_response.status_code}")

                if api_response.status_code == 200:
                    api_data = api_response.json()
                    break
                elif api_response.status_code == 403:
                    # Пробуем обновить сессию
                    status_placeholder.text("Ошибка 403, пробуем заново...")
                    time.sleep(2)
                    continue
                else:
                    time.sleep(1)

            except Exception as e:
                status_placeholder.text(f"Попытка {attempt + 1} не удалась: {str(e)[:50]}")
                time.sleep(2)

        progress_placeholder.progress(100)

        if api_data:
            status_placeholder.text("Готово!")
            return api_data
        else:
            status_placeholder.text("Не удалось получить данные от API")
            return None

    except WebDriverException as e:
        status_placeholder.text(f"Ошибка драйвера: {str(e)[:100]}")
        return None
    except Exception as e:
        status_placeholder.text(f"Ошибка: {str(e)[:100]}")
        return None
    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass


def extract_correct_answers(data):
    """
    Извлекает все correct_answers из структуры данных
    """
    answers = []

    def find_answers(obj):
        if isinstance(obj, dict):
            # Ищем разные варианты ключей с ответами
            answer_keys = ['correct_answers', 'correctAnswers', 'answer', 'answers', 'correct', 'solution']

            for key in answer_keys:
                if key in obj:
                    value = obj[key]
                    if isinstance(value, (list, tuple)):
                        for item in value:
                            if item and str(item).strip():
                                answers.append(str(item).strip())
                    elif value and str(value).strip():
                        answers.append(str(value).strip())

            # Рекурсивно обходим все значения
            for value in obj.values():
                find_answers(value)

        elif isinstance(obj, list):
            for item in obj:
                find_answers(item)
        elif isinstance(obj, (str, int, float)) and obj:
            # Иногда ответы могут быть просто значениями
            if len(str(obj)) < 100:  # Не слишком длинные строки
                pass  # Не добавляем случайные строки

    find_answers(data)
    return answers


# Настройка страницы
st.set_page_config(
    page_title="Яндекс.Образование - Парсер ответов",
    page_icon="📚",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# Заголовок
st.title("📚 Парсер ответов Яндекс.Образование")
st.markdown("---")

# Информация о статусе
with st.expander("🔧 Диагностика системы", expanded=False):
    st.write("Проверка компонентов:")
    issues = check_chrome_driver()
    if issues:
        st.error("Обнаружены проблемы:")
        for issue in issues:
            st.write(f"- {issue}")
        st.warning("Приложение может не работать. Убедитесь, что Chrome и ChromeDriver установлены.")
    else:
        st.success("✅ Все компоненты найдены")

# Описание
st.markdown("""
Это приложение позволяет извлекать правильные ответы из заданий на Яндекс.Образование.
Поддерживаются ссылки с `/variants/` и `/collections/`.
""")

# Ввод URL
url = st.text_input(
    "Вставьте ссылку на задание:",
    placeholder="https://education.yandex.ru/ege/inf/variants/.../task/1",
    help="Поддерживаются ссылки на варианты и коллекции"
)

# Кнопка запуска
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    start_button = st.button("🔍 Найти ответы", type="primary", use_container_width=True)

st.markdown("---")

# Места для прогресса и статуса
progress_placeholder = st.empty()
status_placeholder = st.empty()
answers_placeholder = st.empty()
download_placeholder = st.empty()

# Обработка нажатия кнопки
if start_button:
    if url:
        # Очищаем предыдущие результаты
        progress_placeholder.empty()
        status_placeholder.empty()
        answers_placeholder.empty()
        download_placeholder.empty()

        # Создаем индикатор прогресса
        progress_bar = progress_placeholder.progress(0)
        status_text = status_placeholder.info("🔄 Начинаем работу...")

        # Получаем данные
        api_data = get_yandex_data(url, progress_bar, status_text)

        if api_data:
            # Извлекаем ответы
            answers = extract_correct_answers(api_data)

            if answers:
                # Показываем результаты
                answers_placeholder.markdown("### ✅ Найденные ответы:")

                # Создаем нумерованный список ответов
                answers_text = ""
                for i, answer in enumerate(answers, 1):
                    answers_text += f"{i}. {answer}\n"
                    answers_placeholder.markdown(f"{i}. **{answer}**")

                answers_placeholder.markdown(f"**Всего найдено: {len(answers)}**")

                # Кнопка для скачивания
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"answers_{timestamp}.txt"

                download_placeholder.download_button(
                    label="📥 Скачать ответы текстовым файлом",
                    data=answers_text,
                    file_name=filename,
                    mime="text/plain",
                    help="Сохранить все найденные ответы в текстовый файл",
                    use_container_width=True
                )

                status_text.success("✅ Готово! Ответы найдены.")
            else:
                answers_placeholder.warning("❌ В полученных данных не найдено ответов")
                status_text.warning("⚠️ Завершено, но ответы не найдены")

                # Сохраняем сырые данные для отладки
                with open('debug_api_response.json', 'w', encoding='utf-8') as f:
                    json.dump(api_data, f, indent=2, ensure_ascii=False)
                st.info("Сырой ответ API сохранен в debug_api_response.json для анализа")
        else:
            status_text.error("❌ Не удалось получить данные. Проверьте ссылку или попробуйте позже.")

            # Дополнительная диагностика
            with st.expander("🔧 Диагностика ошибки"):
                st.write("""
                Возможные причины:
                1. Неправильная ссылка
                2. Требуется авторизация на Яндекс.Образовании
                3. Проблемы с ChromeDriver на сервере
                4. Блокировка запросов со стороны Яндекса
                """)
    else:
        st.warning("⚠️ Вставьте ссылку перед запуском")

# Инструкция
with st.expander("📖 Как это работает", expanded=False):
    st.markdown("""
    ### Пошаговая инструкция:
    1. Вставьте ссылку на задание с Яндекс.Образования
    2. Нажмите кнопку "Найти ответы"
    3. Дождитесь завершения процесса (займет 20-30 секунд)
    4. Получите список всех найденных ответов
    5. При необходимости скачайте их текстовым файлом

    ### Поддерживаемые форматы ссылок:
    - `https://education.yandex.ru/ege/inf/variants/.../task/1`
    - `https://education.yandex.ru/ege/inf/collections/.../task/1`

    ### Важно:
    - Для работы требуется установленный Chrome и ChromeDriver
    - Некоторые задания могут требовать авторизации
    - При первом запуске может потребоваться дополнительное время
    """)

# Футер
st.markdown("---")
st.markdown(
    """
    <div style='text-align: center; color: gray; padding: 10px;'>
        <p>⚡ Разработано для образовательных целей</p>
        <p style='font-size: 0.8em;'>Если приложение не работает, проверьте установку Chrome и ChromeDriver</p>
    </div>
    """,
    unsafe_allow_html=True
)