
document.addEventListener("DOMContentLoaded", () => {

    const root = document.documentElement;

    const themeButton = document.getElementById("themeToggle");
    const themeIcon = document.getElementById("themeToggleIcon");
    const languageLabel = document.getElementById("currentLanguageLabel");

    let currentTranslations = {};
    let languageRequestId = 0;

    const SUPPORTED_LANGUAGES = {
        en: {
            label: "EN",
            file: "en"
        },
        km: {
            label: "KM",
            file: "kh"
        },
        zh: {
            label: "中文",
            file: "zh"
        }
    };

    function getValidLanguage(language) {
        return SUPPORTED_LANGUAGES[language] ? language : "en";
    }

    /* =====================================
       THEME
    ===================================== */

    function applyTheme(theme, notify = true) {

        const selected = theme === "dark" ? "dark" : "light";

        root.setAttribute("data-theme", selected);
        root.setAttribute("data-bs-theme", selected);

        try {
            localStorage.setItem("room-rental-theme", selected);
        } catch (error) {
            console.warn("Unable to save theme:", error);
        }

        if (themeIcon) {
            themeIcon.className = selected === "dark"
                ? "bi bi-sun-fill"
                : "bi bi-moon-stars-fill";
        }

        if (themeButton) {
            const label = selected === "dark"
                ? "Switch to light mode"
                : "Switch to dark mode";

            themeButton.setAttribute("aria-label", label);
            themeButton.setAttribute("title", label);
            themeButton.setAttribute(
                "aria-pressed",
                selected === "dark" ? "true" : "false"
            );
        }

        if (notify) {
            document.dispatchEvent(
                new CustomEvent("room-rental:theme-changed", {
                    detail: { theme: selected }
                })
            );
        }
    }


    /* =====================================
       TRANSLATION HELPERS
    ===================================== */

    function getTranslation(key) {

        return key.split(".").reduce((value, part) => {
            return value && value[part] !== undefined
                ? value[part]
                : undefined;
        }, currentTranslations);
    }


    function translatePage() {

        // Regular text
        document.querySelectorAll("[data-i18n]").forEach(element => {

            const translation = getTranslation(element.dataset.i18n);

            if (translation === undefined) return;

            const textNode = Array.from(element.childNodes).find(
                node =>
                    node.nodeType === Node.TEXT_NODE &&
                    node.textContent.trim() !== ""
            );

            if (textNode) {
                textNode.textContent = translation;
            } else {
                element.prepend(
                    document.createTextNode(translation)
                );
            }
        });


        // Input placeholders
        document.querySelectorAll("[data-i18n-placeholder]").forEach(element => {

            const translation = getTranslation(
                element.dataset.i18nPlaceholder
            );

            if (translation !== undefined) {
                element.setAttribute("placeholder", translation);
            }
        });


        // Tooltips and titles
        document.querySelectorAll("[data-i18n-title]").forEach(element => {

            const translation = getTranslation(
                element.dataset.i18nTitle
            );

            if (translation !== undefined) {
                element.setAttribute("title", translation);
            }
        });


        // Accessibility labels
        document.querySelectorAll("[data-i18n-aria-label]").forEach(element => {

            const translation = getTranslation(
                element.dataset.i18nAriaLabel
            );

            if (translation !== undefined) {
                element.setAttribute("aria-label", translation);
            }
        });


        // Document language
        const language = getValidLanguage(
            localStorage.getItem("room-rental-language") || "en"
        );

        root.setAttribute("lang", language);
    }


    /* =====================================
       LANGUAGE CONTROLS
    ===================================== */

    function updateLanguageControls(language) {

        const selected = getValidLanguage(language);

        if (languageLabel) {
            languageLabel.textContent =
                SUPPORTED_LANGUAGES[selected].label;
        }

        document.querySelectorAll(".language-choice").forEach(button => {

            const isActive = button.dataset.language === selected;

            button.classList.toggle("active", isActive);

            button.setAttribute(
                "aria-checked",
                isActive ? "true" : "false"
            );
        });
    }


    /* =====================================
       LOAD LANGUAGE
    ===================================== */

    async function applyLanguage(language) {

        const selected = getValidLanguage(language);
        const requestId = ++languageRequestId;

        const fileName = SUPPORTED_LANGUAGES[selected].file;

        const cacheKey = `room-rental-translations-v3-${selected}`;

        // Save preference immediately.
        try {
            localStorage.setItem(
                "room-rental-language",
                selected
            );
        } catch (error) {
            console.warn("Unable to save language preference:", error);
        }

        root.setAttribute("lang", selected);

        updateLanguageControls(selected);

        // Apply cached translations immediately.
        try {
            const cached = localStorage.getItem(cacheKey);

            if (cached) {
                const translations = JSON.parse(cached);

                if (requestId === languageRequestId) {
                    currentTranslations = translations;
                    translatePage();
                }
            }
        } catch (error) {
            console.warn("Translation cache unavailable:", error);
        }

        // Load latest translation file.
        try {

            const response = await fetch(
                `/static/lang/${fileName}.json`,
                { cache: "no-cache" }
            );

            if (!response.ok) {
                throw new Error(
                    `Cannot load ${fileName}.json: ${response.status}`
                );
            }

            const translations = await response.json();

            if (requestId !== languageRequestId) return;

            currentTranslations = translations;

            translatePage();
            updateLanguageControls(selected);

            try {
                localStorage.setItem(
                    cacheKey,
                    JSON.stringify(translations)
                );
            } catch (error) {
                console.warn("Unable to cache translations:", error);
            }

            document.dispatchEvent(
                new CustomEvent("room-rental:language-changed", {
                    detail: { language: selected }
                })
            );

        } catch (error) {

            if (requestId === languageRequestId) {
                console.error("Language loading error:", error);
            }
        }
    }


    /* =====================================
       INITIALIZE
    ===================================== */

    let savedTheme = "light";
    let savedLanguage = "en";

    try {

        savedTheme =
            localStorage.getItem("room-rental-theme") ||
            localStorage.getItem("roomRentalTheme") ||
            "light";

        savedLanguage = getValidLanguage(
            localStorage.getItem("room-rental-language") || "en"
        );

    } catch (error) {
        console.warn("Unable to read preferences:", error);
    }

    applyTheme(savedTheme, false);
    applyLanguage(savedLanguage);


    /* =====================================
       THEME BUTTON
    ===================================== */

    if (themeButton) {

        themeButton.addEventListener("click", event => {

            event.preventDefault();

            const currentTheme = root.getAttribute("data-theme");

            applyTheme(
                currentTheme === "dark" ? "light" : "dark"
            );
        });
    }


    /* =====================================
       LANGUAGE BUTTONS
    ===================================== */

    document.querySelectorAll(".language-choice").forEach(button => {

        button.addEventListener("click", event => {

            event.preventDefault();

            applyLanguage(button.dataset.language);
        });
    });


    /* =====================================
       DYNAMIC CONTENT SUPPORT
    ===================================== */

    window.roomRentalTranslatePage = translatePage;

    document.addEventListener(
        "room-rental:content-updated",
        translatePage
    );

});
