(() => {
  "use strict";

  const initial = window.__CHATLAB_INITIAL__ || {};
  let currentInfo = initial.info || {};
  let historyItems = Array.isArray(initial.history) ? initial.history.slice() : [];
  let participants = Array.isArray(initial.participants) ? initial.participants.slice() : [];
  let ws = null;
  let wsReconnectTimer = null;
  let reqCounter = 0;

  const el = {
    room: document.getElementById("header-room"),
    container: document.getElementById("header-container"),
    clientIp: document.getElementById("header-client-ip"),
    serverIp: document.getElementById("header-server-ip"),
    protocol: document.getElementById("header-protocol"),
    port: document.getElementById("header-port"),
    statusBadge: document.getElementById("header-status-badge"),
    statusLabel: document.getElementById("header-status-label"),
    statusBanner: document.getElementById("status-banner"),
    statusReason: document.getElementById("status-reason"),
    wsIndicator: document.getElementById("ws-link-indicator"),
    endpointSummary: document.getElementById("socket-endpoint-summary"),
    nicknameInput: document.getElementById("nickname-input"),
    btnConnect: document.getElementById("btn-connect"),
    btnDisconnect: document.getElementById("btn-disconnect"),
    btnReconnect: document.getElementById("btn-reconnect"),
    messagesList: document.getElementById("messages-list"),
    messageForm: document.getElementById("message-form"),
    recipientSelect: document.getElementById("recipient-select"),
    messageInput: document.getElementById("message-input"),
    btnSend: document.getElementById("btn-send"),
    participantsCount: document.getElementById("participants-count"),
    participantsList: document.getElementById("participants-list"),
    techSrcIp: document.getElementById("tech-src-ip"),
    techSrcPort: document.getElementById("tech-src-port"),
    techDstIp: document.getElementById("tech-dst-ip"),
    techDstPort: document.getElementById("tech-dst-port"),
    techProtocol: document.getElementById("tech-protocol"),
    techState: document.getElementById("tech-state"),
    techHeartbeat: document.getElementById("tech-heartbeat"),
    techRtt: document.getElementById("tech-rtt"),
    techSent: document.getElementById("tech-sent"),
    techConfirmed: document.getElementById("tech-confirmed"),
    techReceived: document.getElementById("tech-received"),
  };

  const apelidoInicial = new URLSearchParams(window.location.search).get('apelido');
  if (apelidoInicial) el.nicknameInput.value = apelidoInicial.slice(0, 24);

  function formatTime(isoStr) {
    if (!isoStr || typeof isoStr !== "string") return "—";
    if (isoStr.includes("T")) {
      return isoStr.split("T")[1].slice(0, 8);
    }
    return isoStr;
  }

  function renderInfo(info) {
    if (!info) return;
    currentInfo = info;

    el.room.textContent = info.room_name || "Sala Bate-Papo";
    el.container.textContent = info.container_name || "—";
    el.clientIp.textContent = info.source_ip || "—";
    el.serverIp.textContent = info.dest_ip || "—";
    el.protocol.textContent = info.protocol || "TCP";
    el.port.textContent = info.dest_port || "5000";

    const st = info.state || "disconnected";
    el.statusBadge.className = `status-badge status-${st}`;
    el.statusBadge.dataset.state = st;
    el.statusLabel.textContent = info.state_label || st;

    el.statusBanner.className = `status-banner banner-${st}`;
    el.statusReason.textContent = info.status_reason || "";

    const srcPortTxt = info.source_port ? `:${info.source_port}` : "";
    el.endpointSummary.textContent = `${info.source_ip || ""}${srcPortTxt} → ${info.dest_ip || ""}:${info.dest_port || ""}`;

    // Atualiza controles conforme estado
    const isConnectedLike = st === "connected" || st === "waiting_response" || st === "unavailable";
    const isBusy = st === "connecting" || st === "reconnecting";
    el.btnConnect.disabled = isConnectedLike || isBusy;
    el.btnDisconnect.disabled = st === "disconnected";
    el.btnReconnect.disabled = isBusy;
    el.nicknameInput.disabled = info.joined === true || isBusy;
    el.btnSend.disabled = st === "disconnected" || isBusy;

    // Painel técnico
    el.techSrcIp.textContent = info.source_ip || "—";
    el.techSrcPort.textContent = info.source_port ? String(info.source_port) : "—";
    el.techDstIp.textContent = info.dest_ip || "—";
    el.techDstPort.textContent = String(info.dest_port || "5000");
    el.techProtocol.textContent = info.protocol || "TCP";
    el.techState.textContent = info.state_label || st;
    el.techHeartbeat.textContent = info.last_heartbeat_ack ? formatTime(info.last_heartbeat_ack) : "—";
    el.techRtt.textContent = info.app_rtt_ms !== null && info.app_rtt_ms !== undefined
      ? `${info.app_rtt_ms} ms`
      : "—";
    el.techSent.textContent = String(info.messages_sent ?? 0);
    el.techConfirmed.textContent = String(info.messages_confirmed ?? 0);
    el.techReceived.textContent = String(info.messages_received ?? 0);
  }

  function renderParticipants(list) {
    participants = Array.isArray(list) ? list : [];
    const selectedBefore = el.recipientSelect.value || "all";
    const myNick = (currentInfo.nickname || "").toLowerCase();

    el.participantsCount.textContent = String(participants.length);
    el.participantsList.textContent = "";

    // Atualiza dropdown de destinatários preservando seleção válida
    el.recipientSelect.textContent = "";
    const optAll = document.createElement("option");
    optAll.value = "all";
    optAll.textContent = "Todos";
    el.recipientSelect.appendChild(optAll);

    let stillExists = selectedBefore === "all";

    if (participants.length === 0) {
      const emptyLi = document.createElement("li");
      emptyLi.style.color = "var(--text-muted)";
      emptyLi.style.fontSize = "12px";
      emptyLi.style.padding = "8px";
      emptyLi.textContent = "Nenhum participante conectado no momento.";
      el.participantsList.appendChild(emptyLi);
    } else {
      for (const p of participants) {
        const nick = p.nickname || "";
        if (!nick) continue;
        const isSelf = nick.toLowerCase() === myNick;

        if (!isSelf) {
          const opt = document.createElement("option");
          opt.value = nick;
          opt.textContent = `${nick} (privado)`;
          el.recipientSelect.appendChild(opt);
          if (selectedBefore === nick) {
            stillExists = true;
          }
        }

        const li = document.createElement("li");
        li.className = "participant-item";
        if (isSelf) li.classList.add("is-self");
        if (!isSelf && selectedBefore === nick) li.classList.add("selected");

        const left = document.createElement("span");
        left.className = "participant-name";
        const dot = document.createElement("span");
        dot.className = "avail-dot";
        left.appendChild(dot);

        const nameTxt = document.createElement("span");
        nameTxt.textContent = isSelf ? `${nick} (você)` : nick;
        left.appendChild(nameTxt);

        const right = document.createElement("span");
        right.className = "mono";
        right.style.fontSize = "11px";
        right.style.color = "var(--text-muted)";
        right.textContent = p.available === false ? "Indisponível" : "Disponível";

        li.appendChild(left);
        li.appendChild(right);

        if (!isSelf) {
          li.addEventListener("click", () => {
            el.recipientSelect.value = el.recipientSelect.value === nick ? "all" : nick;
            renderParticipants(participants);
            el.messageInput.focus();
          });
        }
        el.participantsList.appendChild(li);
      }
    }

    el.recipientSelect.value = stillExists ? selectedBefore : "all";
  }

  function createMessageNode(item) {
    const category = item.category || "public";
    const card = document.createElement("div");
    card.className = `msg-card msg-${category}`;
    if (item.direction === "outgoing") {
      card.classList.add("msg-outgoing");
    }
    if (item.id) {
      card.dataset.msgId = item.id;
    }

    const top = document.createElement("div");
    top.className = "msg-top";

    const authorWrap = document.createElement("div");
    authorWrap.className = "msg-author-wrap";

    const senderEl = document.createElement("span");
    senderEl.className = "msg-sender";
    senderEl.textContent = item.sender || "Sistema";
    authorWrap.appendChild(senderEl);

    const tagEl = document.createElement("span");
    if (category === "private") {
      tagEl.className = "msg-tag tag-private";
      tagEl.textContent = item.direction === "outgoing"
        ? `Privado → ${item.recipient}`
        : `Privado de ${item.sender}`;
    } else if (category === "system") {
      tagEl.className = "msg-tag tag-system";
      tagEl.textContent = "Sala";
    } else if (category === "error") {
      tagEl.className = "msg-tag tag-error";
      tagEl.textContent = "Aviso / Erro";
    } else {
      tagEl.className = "msg-tag tag-public";
      tagEl.textContent = "Público";
    }
    authorWrap.appendChild(tagEl);

    const timeEl = document.createElement("span");
    timeEl.className = "msg-time mono";
    timeEl.textContent = formatTime(item.timestamp);

    top.appendChild(authorWrap);
    top.appendChild(timeEl);
    card.appendChild(top);

    const bodyEl = document.createElement("div");
    bodyEl.className = "msg-body";
    bodyEl.textContent = item.content || "";
    card.appendChild(bodyEl);

    if (item.delivery_label) {
      const footer = document.createElement("div");
      footer.className = "msg-footer";
      const pill = document.createElement("span");
      pill.className = `delivery-pill delivery-${item.delivery_status || "pending"}`;
      pill.textContent = item.delivery_label;
      footer.appendChild(pill);
      card.appendChild(footer);
    }

    return card;
  }

  function renderHistory(items) {
    historyItems = Array.isArray(items) ? items : [];
    el.messagesList.textContent = "";

    if (historyItems.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "Nenhuma mensagem exibida ainda. Clique em Conectar para entrar na sala via socket TCP.";
      el.messagesList.appendChild(empty);
      return;
    }

    for (const item of historyItems) {
      el.messagesList.appendChild(createMessageNode(item));
    }
    el.messagesList.scrollTop = el.messagesList.scrollHeight;
  }

  function upsertHistoryItem(item) {
    if (!item) return;
    if (item.id) {
      const idx = historyItems.findIndex((x) => x.id === item.id);
      if (idx >= 0) {
        historyItems[idx] = item;
        const existingNode = el.messagesList.querySelector(`[data-msg-id="${CSS.escape(item.id)}"]`);
        const newNode = createMessageNode(item);
        if (existingNode && existingNode.parentNode) {
          existingNode.parentNode.replaceChild(newNode, existingNode);
          return;
        }
      }
    }
    historyItems.push(item);
    const empty = el.messagesList.querySelector(".empty-state");
    if (empty) empty.remove();
    el.messagesList.appendChild(createMessageNode(item));
    el.messagesList.scrollTop = el.messagesList.scrollHeight;
  }

  function connectWebSocket() {
    if (wsReconnectTimer) {
      clearTimeout(wsReconnectTimer);
      wsReconnectTimer = null;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws`;
    ws = new WebSocket(url);

    ws.addEventListener("open", () => {
      el.wsIndicator.textContent = "WebSocket local: ativo";
      el.wsIndicator.style.color = "var(--green)";
    });

    ws.addEventListener("message", (evt) => {
      let msg;
      try {
        msg = JSON.parse(evt.data);
      } catch (_err) {
        return;
      }

      if (msg.event === "snapshot") {
        renderInfo(msg.info);
        renderParticipants(msg.participants);
        renderHistory(msg.history);
        return;
      }

      if (msg.state) {
        renderInfo(msg.state);
      }

      if (msg.event === "history_item" || msg.event === "message_status") {
        upsertHistoryItem(msg.item);
      } else if (msg.event === "users_update") {
        renderParticipants(msg.participants);
      } else if (msg.event === "action_result" && msg.ok === false && msg.error) {
        el.statusReason.textContent = msg.error;
      }
    });

    ws.addEventListener("close", () => {
      el.wsIndicator.textContent = "WebSocket local: reconectando...";
      el.wsIndicator.style.color = "var(--amber)";
      wsReconnectTimer = setTimeout(connectWebSocket, 1500);
    });

    ws.addEventListener("error", () => {
      try { ws.close(); } catch (_e) {}
    });
  }

  async function postJson(path, body) {
    const resp = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    return resp.json();
  }

  function sendWsOrRest(action, payload, restPath) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      reqCounter += 1;
      ws.send(JSON.stringify({ action, req_id: reqCounter, ...payload }));
      return;
    }
    postJson(restPath, payload).then((res) => {
      if (res.info) renderInfo(res.info);
      if (res.ok === false && res.error) {
        el.statusReason.textContent = res.error;
      }
    }).catch(() => {});
  }

  el.btnConnect.addEventListener("click", () => {
    const nickname = el.nicknameInput.value.trim();
    sendWsOrRest("connect", { nickname }, "/api/connect");
  });

  el.btnDisconnect.addEventListener("click", () => {
    sendWsOrRest("disconnect", {}, "/api/disconnect");
  });

  el.btnReconnect.addEventListener("click", () => {
    const nickname = el.nicknameInput.value.trim();
    sendWsOrRest("reconnect", { nickname }, "/api/reconnect");
  });

  el.recipientSelect.addEventListener("change", () => {
    renderParticipants(participants);
  });

  el.messageForm.addEventListener("submit", (evt) => {
    evt.preventDefault();
    const content = el.messageInput.value.trim();
    if (!content) return;
    const recipient = el.recipientSelect.value || "all";
    el.messageInput.value = "";
    sendWsOrRest("send_message", { content, recipient }, "/api/message");
    el.messageInput.focus();
  });

  // Render inicial + conexão WebSocket
  renderInfo(currentInfo);
  renderParticipants(participants);
  renderHistory(historyItems);
  connectWebSocket();
})();
