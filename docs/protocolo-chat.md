# Protocolo de Aplicação do ChatLab

## 1. Transporte e Enquadramento (Framing)

- **Protocolo de transporte:** TCP (`AF_INET`, `SOCK_STREAM`), porta padrão `5000`.
- **Formato de mensagem:** JSON UTF-8 compacto em uma linha, delimitado por `\n` (`0x0A`).
- **Tamanho máximo do quadro:** `8192` bytes (`MAX_FRAME_BYTES`).
- **Tamanho máximo do conteúdo textual:** `1000` caracteres (`MAX_CONTENT_LENGTH`).
- **Tratamento de fluxo TCP:** servidor e cliente utilizam buffer incremental (`LineFrameBuffer`) para lidar corretamente com fragmentação (leitura parcial em `recv()`) e coalescência (várias mensagens na mesma chamada `recv()`).

## 2. Estrutura Padrão da Mensagem

```json
{
  "type": "message",
  "sender": "Aluno01",
  "recipient": "all",
  "content": "Boa noite, pessoal!",
  "msg_id": "a1b2c3d4e5f6",
  "timestamp": "2026-12-03T10:00:00"
}
```

## 3. Tipos de Mensagens Suportados

| Tipo | Direção | Descrição |
|---|---|---|
| `join` | Cliente → Servidor / Broadcast | Solicita entrada na sala com `sender` (apelido único de 2 a 24 caracteres). |
| `leave` | Cliente → Servidor / Broadcast | Notifica saída limpa da sala. |
| `message` | Cliente ↔ Servidor | Mensagem pública encaminhada a todos os participantes (exceto remetente, que recebe `message_ack`). |
| `private_message` | Cliente → Servidor → Destinatário | Mensagem privada encaminhada exclusivamente ao usuário indicado em `recipient`. |
| `users` | Servidor → Cliente(s) | Lista atualizada de participantes conectados e disponíveis. |
| `heartbeat` | Cliente → Servidor | Sonda periódica em nível de aplicação (`HEARTBEAT_INTERVAL`, padrão `4s`) para detectar falhas silenciosas (como regras `DROP`). |
| `heartbeat_ack` | Servidor → Cliente | Confirmação de recebimento do heartbeat; permite calcular RTT em nível de aplicação. |
| `message_ack` | Servidor → Cliente | Confirmação explícita de recebimento/processamento de `join`, `message`, `private_message` ou `leave`. |
| `error` | Servidor → Cliente | Erro estruturado (`NICKNAME_IN_USE`, `USER_NOT_FOUND`, `PROTOCOL_ERROR`, etc.). |

## 4. Máquina de Estados do Cliente

- `disconnected` (**Desconectado**)
- `connecting` (**Conectando**)
- `connected` (**Conectado**)
- `waiting_response` (**Aguardando resposta**) — envio realizado ao buffer TCP, mas sem `message_ack`/`heartbeat_ack` ainda.
- `unavailable` (**Comunicação indisponível**) — timeout de aplicação (`HEARTBEAT_TIMEOUT`, padrão `10s`), `TCP RST` ou `EOF`.
- `reconnecting` (**Reconectando**)
