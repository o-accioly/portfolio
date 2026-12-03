"""Privacy banner and the persistent "Privacy choices" control.

Accept and reject are written as the same kind of action, with the same weight: neither is the
"easy" button. `{days}` is the analytics retention in days.
"""

COPY = {
    "pt-br": {
        "title": "Privacidade",
        "text": "O site conta visitas sem cookie e sem identificar ninguém. Se você permitir, ele também mede quanto tempo você lê e até onde rola cada página, com um identificador aleatório. Nada vai para terceiros, e você muda de ideia quando quiser.",
        "policy": "Política de cookies",
        "accept": "Aceitar medição",
        "reject": "Recusar medição",
        "customise": "Personalizar",
        "save": "Salvar escolha",
        "close": "Fechar",
        "reopen": "Escolhas de privacidade",
        "necessary": {
            "title": "Necessários",
            "text": "Lembram esta escolha, o tema e os cursores. Não medem nem identificam você.",
            "state": "Sempre ligados",
        },
        "analytics": {
            "title": "Medição",
            "text": "Tempo de leitura e rolagem de cada página, com um identificador aleatório, guardados por {days} dias.",
        },
        "status_on": "Medição ligada",
        "status_off": "Medição desligada",
        "saved_on": "Escolha salva: medição ligada.",
        "saved_off": "Escolha salva: medição desligada.",
        "error": "Não deu para salvar agora. Tente de novo.",
    },
    "en": {
        "title": "Privacy",
        "text": "The site counts visits without cookies and without identifying anyone. If you allow it, it also measures how long you read and how far you scroll each page, with a random identifier. Nothing goes to third parties, and you can change your mind whenever you like.",
        "policy": "Cookie policy",
        "accept": "Accept measurement",
        "reject": "Decline measurement",
        "customise": "Customise",
        "save": "Save choice",
        "close": "Close",
        "reopen": "Privacy choices",
        "necessary": {
            "title": "Necessary",
            "text": "Remember this choice, the theme and the cursors. They do not measure or identify you.",
            "state": "Always on",
        },
        "analytics": {
            "title": "Measurement",
            "text": "Reading time and scroll depth for each page, with a random identifier, kept for {days} days.",
        },
        "status_on": "Measurement on",
        "status_off": "Measurement off",
        "saved_on": "Choice saved: measurement on.",
        "saved_off": "Choice saved: measurement off.",
        "error": "Could not save right now. Please try again.",
    },
    "es": {
        "title": "Privacidad",
        "text": "El sitio cuenta visitas sin cookies y sin identificar a nadie. Si lo permites, también mide cuánto tiempo lees y hasta dónde te desplazas en cada página, con un identificador aleatorio. Nada va a terceros, y puedes cambiar de idea cuando quieras.",
        "policy": "Política de cookies",
        "accept": "Aceptar medición",
        "reject": "Rechazar medición",
        "customise": "Personalizar",
        "save": "Guardar elección",
        "close": "Cerrar",
        "reopen": "Opciones de privacidad",
        "necessary": {
            "title": "Necesarias",
            "text": "Recuerdan esta elección, el tema y los cursores. No te miden ni te identifican.",
            "state": "Siempre activadas",
        },
        "analytics": {
            "title": "Medición",
            "text": "Tiempo de lectura y desplazamiento de cada página, con un identificador aleatorio, guardados durante {days} días.",
        },
        "status_on": "Medición activada",
        "status_off": "Medición desactivada",
        "saved_on": "Elección guardada: medición activada.",
        "saved_off": "Elección guardada: medición desactivada.",
        "error": "No se pudo guardar ahora. Inténtalo de nuevo.",
    },
}
