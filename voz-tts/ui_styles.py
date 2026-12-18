"""Estilos CSS del estudio local Voz TTS."""

STUDIO_CSS = """
/* Variables de color y tema */
:root {
    --studio-bg: #0b0d12;
    --studio-panel: #151820;
    --studio-panel-strong: #1b1f29;
    --studio-border: #293040;
    --studio-border-soft: #202635;
    --studio-text: #f1f4f8;
    --studio-dim: #9da7b8;
    --studio-accent: #74a9ff;
    --studio-accent-hover: #91bbff;
    --studio-accent-ink: #091426;
    --studio-danger-border: #c04a4a;
    --studio-danger-text: #ff6b6b;
    --studio-input-bg: #18181c;
}

/* Fondo y tipografía general */
body,
.gradio-container,
.gradio-container .app,
.gradio-container .main.fillable {
    background: var(--studio-bg) !important;
    font-family: "Segoe UI", "Segoe UI Variable Text", system-ui, sans-serif !important;
    color: var(--studio-text) !important;
}

/* Container flexible sin ancho fijo */
.gradio-container .fillable,
.gradio-container .app {
    max-width: none !important;
    width: 100% !important;
    margin: 0 !important;
    padding: 0 !important;
}

/* Variables del tema Gradio 6 */
.gradio-container {
    --body-text-color: var(--studio-text) !important;
    --body-text-color-subdued: var(--studio-dim) !important;
    --block-background-fill: var(--studio-panel) !important;
    --block-border-color: var(--studio-border) !important;
    --block-border-width: 1px !important;
    --block-radius: 12px !important;
    --block-shadow: none !important;
    --block-padding: 20px !important;
    --block-label-text-color: var(--studio-dim) !important;
    --block-title-text-color: var(--studio-dim) !important;
    --background-fill-primary: var(--studio-panel) !important;
    --background-fill-secondary: var(--studio-input-bg) !important;
    --border-color-primary: var(--studio-border) !important;
    --border-color-accent: var(--studio-accent) !important;
    --color-accent: var(--studio-accent) !important;
    --color-accent-fg: var(--studio-accent-ink) !important;
    --input-background-fill: var(--studio-input-bg) !important;
    --input-border-color: var(--studio-border) !important;
    --input-border-width: 1px !important;
    --input-placeholder-color: #8a8a8a !important;
    --input-shadow: none !important;
    --input-shadow-active: none !important;
    --button-primary-background-fill: var(--studio-accent) !important;
    --button-primary-background-fill-hover: var(--studio-accent-hover) !important;
    --button-primary-border-color: var(--studio-accent) !important;
    --button-primary-border-color-hover: var(--studio-accent-hover) !important;
    --button-primary-text-color: var(--studio-accent-ink) !important;
    --button-primary-text-color-hover: var(--studio-accent-ink) !important;
    --button-secondary-background-fill: transparent !important;
    --button-secondary-background-fill-hover: rgba(74, 144, 217, 0.15) !important;
    --button-secondary-border-color: var(--studio-border) !important;
    --button-secondary-border-color-hover: var(--studio-accent) !important;
    --button-secondary-text-color: var(--studio-text) !important;
    --button-secondary-text-color-hover: var(--studio-accent) !important;
    --button-cancel-background-fill: transparent !important;
    --button-cancel-background-fill-hover: rgba(192, 74, 74, 0.15) !important;
    --button-cancel-border-color: var(--studio-danger-border) !important;
    --button-cancel-border-color-hover: var(--studio-danger-border) !important;
    --button-cancel-text-color: var(--studio-danger-text) !important;
    --button-cancel-text-color-hover: var(--studio-danger-text) !important;
    --font-sans: "Segoe UI", system-ui, sans-serif !important;
    --font-mono: "Cascadia Code", "Consolas", monospace !important;
    --slider-color: var(--studio-accent) !important;
    --neutral-200: #3a3a40 !important;
}

/* Cabecera con título */
#app-shell {
    position: relative;
    width: 100%;
    max-width: 1800px;
    margin: 0 auto !important;
    padding: 0 28px 28px 28px;
    box-sizing: border-box;
    gap: 0 !important;
}

#title-block {
    position: absolute;
    top: 24px;
    left: 28px;
    z-index: 5;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
    margin: 0 !important;
}

.app-title {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: 0.1px;
    color: var(--studio-text);
    line-height: 1;
    margin: 0;
}

.app-dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: var(--studio-accent);
    box-shadow: 0 0 10px rgba(74, 144, 217, 0.5);
    flex: none;
    animation: pulse 2s infinite;
}

@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.6; }
}

/* Pestañas tipo píldora */
#main-tabs [role="tablist"] {
    display: flex !important;
    justify-content: flex-end !important;
    gap: 8px !important;
    border: none !important;
    border-bottom: none !important;
    background: transparent !important;
    min-height: 68px;
    align-items: center;
    padding: 18px 0 0 0 !important;
    margin-bottom: 16px !important;
    border-bottom: 1px solid var(--studio-border-soft) !important;
}

#main-tabs [role="tab"] {
    border-radius: 999px !important;
    border: 1px solid var(--studio-border) !important;
    background: transparent !important;
    color: var(--studio-dim) !important;
    font-weight: 600 !important;
    font-size: 14px !important;
    padding: 8px 20px !important;
    box-shadow: none !important;
    transition: background 0.2s ease, color 0.2s ease, border-color 0.2s ease !important;
}

#main-tabs [role="tab"]:hover {
    color: var(--studio-text) !important;
    border-color: var(--studio-accent) !important;
}

#main-tabs [role="tab"][aria-selected="true"] {
    background: var(--studio-accent) !important;
    border-color: var(--studio-accent) !important;
    color: var(--studio-accent-ink) !important;
}

/* Tab wrapper */
#main-tabs .tab-wrapper {
    height: auto !important;
    padding-bottom: 0 !important;
}

#main-tabs .tab-container {
    height: auto !important;
    overflow: visible !important;
}

#main-tabs .tab-container:after {
    display: none !important;
}

/* Paneles de columnas */
#tts-row,
#voces-row {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    align-items: stretch !important;
    gap: 18px !important;
    width: 100% !important;
}

#tts-main-panel,
#tts-side,
#voces-main-panel,
#voces-side {
    background: linear-gradient(145deg, var(--studio-panel), #12151c) !important;
    border: 1px solid var(--studio-border) !important;
    border-radius: 16px !important;
    padding: 18px !important;
    gap: 14px !important;
    box-shadow: 0 16px 36px rgba(0, 0, 0, 0.16) !important;
}

#tts-main-panel,
#voces-main-panel {
    flex: 1 1 auto !important;
    min-width: 0 !important;
}

#tts-side,
#voces-side {
    flex: 0 0 350px !important;
    width: 350px !important;
    max-width: 350px !important;
}

#tts-side {
    position: sticky !important;
    top: 12px !important;
    align-self: flex-start !important;
    max-height: calc(100vh - 24px) !important;
    overflow-y: auto !important;
    z-index: 20 !important;
}

#tts-side > button.label-wrap {
    display: flex !important;
    width: 100% !important;
    min-width: 0 !important;
    min-height: 54px !important;
    margin: 0 0 14px 0 !important;
    padding: 12px 14px !important;
    align-items: center !important;
    gap: 10px !important;
    border: 1px solid rgba(116, 169, 255, 0.34) !important;
    border-left: 3px solid var(--studio-accent) !important;
    border-radius: 12px !important;
    background: linear-gradient(110deg, rgba(116, 169, 255, 0.16), rgba(116, 169, 255, 0.045)) !important;
    color: var(--studio-text) !important;
    font-size: 15px !important;
    font-weight: 700 !important;
    letter-spacing: 0.15px !important;
    text-align: left !important;
    white-space: normal !important;
    overflow-wrap: anywhere;
}

#tts-side > button.label-wrap::before {
    content: "";
    display: block;
    flex: none;
    width: 18px;
    height: 14px;
    background-image:
        linear-gradient(var(--studio-accent), var(--studio-accent)),
        linear-gradient(var(--studio-accent), var(--studio-accent)),
        linear-gradient(var(--studio-accent), var(--studio-accent));
    background-position: top, center, bottom;
    background-size: 100% 2px;
    background-repeat: no-repeat;
}

#tts-side > button.label-wrap > span.icon {
    flex: none;
    margin-left: auto;
}

#tts-side > button.label-wrap:hover {
    background: linear-gradient(110deg, rgba(116, 169, 255, 0.22), rgba(116, 169, 255, 0.075)) !important;
}

#tts-side.compact {
    position: fixed !important;
    inset: 0 0 0 auto !important;
    flex: none !important;
    width: 56px !important;
    max-width: 56px !important;
    height: 100vh !important;
    max-height: 100vh !important;
    padding: 8px 4px !important;
    overflow: hidden !important;
    overscroll-behavior: contain;
    z-index: 60 !important;
    border: 0 !important;
    border-left: 1px solid var(--studio-border) !important;
    border-radius: 12px 0 0 12px !important;
    background: var(--studio-panel) !important;
    box-shadow: -6px 0 24px rgba(0, 0, 0, 0.22) !important;
}

#tts-side.compact.expanded {
    width: min(360px, calc(100vw - 56px)) !important;
    max-width: min(360px, calc(100vw - 56px)) !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    padding: 14px !important;
    border-left: 1px solid var(--studio-border) !important;
    border-radius: 16px 0 0 16px !important;
    box-shadow: -10px 0 36px rgba(0, 0, 0, 0.48) !important;
}

#tts-side.compact:not(.expanded) > button.label-wrap {
    position: relative !important;
    display: flex !important;
    width: 46px !important;
    min-width: 46px !important;
    height: 48px !important;
    min-height: 48px !important;
    margin: 0 !important;
    padding: 0 !important;
    align-items: center !important;
    justify-content: center !important;
    border: 1px solid var(--studio-border-soft) !important;
    border-radius: 12px !important;
    background: transparent !important;
    cursor: pointer !important;
}

#tts-side.compact:not(.expanded) > button.label-wrap:hover {
    background: rgba(116, 169, 255, 0.1) !important;
}

#tts-side.compact:not(.expanded) > button.label-wrap > span:first-child {
    position: absolute !important;
    width: 1px !important;
    height: 1px !important;
    margin: -1px !important;
    overflow: hidden !important;
    clip: rect(0, 0, 0, 0) !important;
    white-space: nowrap !important;
}

#tts-side.compact:not(.expanded) > button.label-wrap > span.icon,
#tts-side.compact:not(.expanded) > div {
    display: none !important;
}

#tts-side.compact:not(.expanded) > button.label-wrap::before {
    content: "";
    display: block;
    width: 20px;
    height: 16px;
    background-image:
        linear-gradient(var(--studio-text), var(--studio-text)),
        linear-gradient(var(--studio-text), var(--studio-text)),
        linear-gradient(var(--studio-text), var(--studio-text));
    background-position: top, center, bottom;
    background-size: 100% 2px;
    background-repeat: no-repeat;
}

/* Texto del guion */
#script-input textarea {
    font-size: 17px !important;
    line-height: 1.6 !important;
    min-height: 320px !important;
    resize: vertical !important;
}

#script-input {
    overflow: hidden;
    border: 1px solid var(--studio-border) !important;
    border-radius: 14px !important;
    background: var(--studio-input-bg) !important;
}

#script-input textarea {
    border: none !important;
    background: transparent !important;
    padding: 22px 24px !important;
}

#script-input label,
#script-input .block-title {
    padding: 12px 16px 0 16px !important;
    color: var(--studio-dim) !important;
}

/* Reproductor de audio */
#tts-player-row {
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) !important;
    gap: 16px !important;
    align-items: center !important;
    border-top: 1px solid var(--studio-border) !important;
    margin-top: 14px !important;
    padding-top: 18px !important;
}

#audio-output {
    min-width: 0 !important;
    width: 100% !important;
}

/* Sin tarjeta propia en paneles */
#tts-main-panel .block,
#tts-side .block,
#voces-main-panel .block,
#voces-side .block {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
}

#tts-side > .block,
#voces-side > .block {
    min-width: 0 !important;
    overflow: hidden !important;
}

/* Contenedor de formulario transparente */
#tts-main-panel .form,
#tts-side .form,
#voces-main-panel .form,
#voces-side .form {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}

#tts-side .block:has(> button.label-wrap),
#voces-side .block:has(> button.label-wrap) {
    width: 100% !important;
    margin: 0 0 8px 0 !important;
    border: 1px solid var(--studio-border-soft) !important;
    border-radius: 12px !important;
    background: rgba(255, 255, 255, 0.018) !important;
    overflow: hidden !important;
}

#tts-side .block > button.label-wrap,
#voces-side .block > button.label-wrap {
    width: 100% !important;
    min-width: 0 !important;
    min-height: 46px;
    padding: 10px 13px !important;
    border: none !important;
    background: transparent !important;
    color: var(--studio-text) !important;
    font-weight: 700 !important;
    text-align: left !important;
    white-space: normal !important;
    overflow-wrap: anywhere;
}

#tts-side .block > button.label-wrap:hover,
#voces-side .block > button.label-wrap:hover {
    background: rgba(116, 169, 255, 0.055) !important;
}

#tts-side .block:has(> button.label-wrap) > div,
#voces-side .block:has(> button.label-wrap) > div {
    padding: 4px 13px 13px 13px !important;
}

/* Sin footer de Gradio */
footer {
    display: none !important;
}

/* Estado y texto */
#generation-status .prose,
#voice-status .prose,
.gradio-container .prose {
    color: var(--studio-dim) !important;
    font-size: 13px !important;
    line-height: 1.4 !important;
}

#generation-status {
    min-height: 42px;
    margin: 2px 0 10px 0 !important;
    padding: 10px 12px;
    border: 1px solid var(--studio-border-soft) !important;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.018) !important;
}

#generation-status code {
    white-space: pre-wrap !important;
    overflow-wrap: anywhere !important;
}

#output-folder-path {
    margin: -4px 0 12px 0 !important;
}

#output-folder-path .prose {
    overflow-wrap: anywhere !important;
    font-size: 12px !important;
}

#generation-progress {
    margin: 0 0 12px 0 !important;
}

#generation-progress .generation-progress-content {
    padding: 10px 12px;
    border: 1px solid var(--studio-border-soft);
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.018);
}

#generation-progress .generation-progress-label {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 8px;
    color: var(--studio-text);
    font-size: 13px;
}

#generation-progress .generation-progress-label strong {
    color: var(--studio-accent);
    font-variant-numeric: tabular-nums;
}

#generation-progress .generation-progress-track {
    height: 9px;
    overflow: hidden;
    border: 1px solid var(--studio-border);
    border-radius: 999px;
    background: var(--studio-input-bg);
}

#generation-progress .generation-progress-track span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, #568de5, #82b4ff);
    transition: width 0.25s ease;
}

/* Botones principales */
#btn-generate,
#btn-save {
    background: var(--studio-accent) !important;
    border: 1px solid var(--studio-accent) !important;
    color: var(--studio-accent-ink) !important;
    font-size: 16px !important;
    font-weight: 600 !important;
    letter-spacing: 0.5px !important;
    border-radius: 12px !important;
    padding: 15px 22px !important;
    transition: all 0.2s ease !important;
    cursor: pointer !important;
}

#btn-generate:hover,
#btn-save:hover {
    background: var(--studio-accent-hover) !important;
    border-color: var(--studio-accent-hover) !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 4px 12px rgba(74, 144, 217, 0.25) !important;
}

/* Botones secundarios */
.gradio-container button.secondary {
    background: transparent !important;
    border: 1px solid var(--studio-border) !important;
    color: var(--studio-text) !important;
    border-radius: 10px !important;
    transition: all 0.15s ease !important;
}

.gradio-container button.secondary:hover {
    border-color: var(--studio-accent) !important;
    color: var(--studio-accent) !important;
}

/* Botón cancelar */
.gradio-container button.stop {
    background: transparent !important;
    border: 1px solid var(--studio-danger-border) !important;
    color: var(--studio-danger-text) !important;
    border-radius: 10px !important;
    transition: background 0.15s ease !important;
}

.gradio-container button.stop:hover {
    background: rgba(192, 74, 74, 0.15) !important;
}

/* Etiquetas y títulos */
.gradio-container .block-title,
.gradio-container label {
    color: var(--studio-dim) !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    letter-spacing: 0.2px !important;
}

.gradio-container textarea,
.gradio-container input[type="text"],
.gradio-container select {
    background: var(--studio-input-bg) !important;
    color: var(--studio-text) !important;
    border: 1px solid var(--studio-border) !important;
    border-radius: 8px !important;
}

.gradio-container textarea:focus,
.gradio-container input[type="text"]:focus,
.gradio-container select:focus {
    border-color: var(--studio-accent) !important;
    box-shadow: none !important;
}

.gradio-container ul[role="listbox"] {
    background: var(--studio-input-bg) !important;
    color: var(--studio-text) !important;
    border: 1px solid var(--studio-border) !important;
    border-radius: 10px !important;
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.4) !important;
    padding: 5px !important;
}

.gradio-container ul[role="listbox"] > li[role="option"] {
    color: var(--studio-text) !important;
    border-radius: 6px !important;
    transition: background 0.12s ease !important;
}

.gradio-container ul[role="listbox"] > li[role="option"]:hover,
.gradio-container ul[role="listbox"] > li[role="option"].selected {
    background: rgba(116, 169, 255, 0.16) !important;
    color: var(--studio-text) !important;
}

.gradio-container textarea::placeholder,
.gradio-container input::placeholder {
    color: #7a7a7a !important;
}

.gradio-container input[type="range"] {
    accent-color: var(--studio-accent) !important;
}

/* Waveform de audio */
.gradio-container waveform,
.gradio-container audio-player,
.gradio-container gradio-audio {
    --waveform-base-color: #596176 !important;
    --waveform-progress-color: var(--studio-accent) !important;
    --range-track-color: #596176 !important;
    --range-track-fill-color: var(--studio-accent) !important;
    --border-color-accent: var(--studio-accent) !important;
}

#audio-output,
#tts-player-row audio-player,
#tts-player-row gradio-audio {
    min-height: 64px !important;
    width: 100% !important;
    opacity: 1 !important;
    overflow: visible !important;
}

#audio-output .waveform-container {
    margin-bottom: 18px !important;
}

#tts-player-row audio-player {
    color-scheme: dark;
    --color-range-track: #3a3a40 !important;
    --color-range-track-fill: var(--studio-accent) !important;
}

/* Responsive: pantallas medianas y grandes */
@media (max-width: 1600px) {
    #tts-side,
    #voces-side {
        flex: 0 0 320px !important;
        width: 320px !important;
        max-width: 320px !important;
    }
}

@media (max-width: 1400px) {
    #tts-row,
    #voces-row {
        flex-direction: column !important;
    }

    #tts-side,
    #voces-side {
        flex: 1 1 auto !important;
        width: 100% !important;
        max-width: none !important;
    }

    #tts-side {
        flex: 1 1 auto !important;
        width: 100% !important;
        max-width: none !important;
    }
}

@media (max-width: 1100px) {
    #app-shell {
        padding: 20px 16px 20px 16px !important;
    }

    #title-block {
        position: static !important;
        margin: 0 0 16px 0 !important;
    }

    #main-tabs [role="tablist"] {
        padding-top: 0 !important;
        justify-content: flex-start !important;
    }
}

@media (max-width: 768px) {
    .app-title {
        font-size: 20px !important;
    }
    
    #main-tabs [role="tablist"] {
        padding: 28px 16px 0 16px !important;
        justify-content: center !important;
    }
    
    #main-tabs [role="tab"] {
        padding: 6px 16px !important;
        font-size: 13px !important;
    }
    
    #voces-side {
        width: 100% !important;
        max-width: none !important;
    }
    
    #tts-main-panel,
    #voces-main-panel {
        padding: 16px !important;
    }
}

#app-shell.controls-compact {
    padding-right: 72px !important;
}
"""
