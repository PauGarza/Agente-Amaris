-- Primera línea de lo que contestó el bot, para que el historial del chat (armado desde la bitácora) sepa qué
-- pasó antes («No encontré "aceite de ricino"…») y para revisar la bitácora sin reproducir el mensaje.

alter table bitacora add column respuesta text;
create index bitacora_chat_ts_idx on bitacora (chat_id, ts);
