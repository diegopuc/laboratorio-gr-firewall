(() => {
  "use strict";

  const fwConfig = window.__FW_CONFIG__ || {};
  document.getElementById('open-chat-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const ip = document.getElementById('chat-host').value.trim();
    const parts = ip.split('.');
    if (parts.length !== 4 || parts.some(p => !/^\d{1,3}$/.test(p) || Number(p) > 255)) {
      alert('Informe um endereço IPv4 válido.');
      return;
    }
    const port = document.getElementById('chat-port').value;
    const nickname = document.getElementById('chat-nickname').value.trim();
    if (!nickname) { alert('Informe um apelido.'); return; }
    window.open(`http://${ip}:${port}/?apelido=${encodeURIComponent(nickname)}`, '_blank', 'noopener');
  });
  let chatEventsTimer = null;
  async function refreshChatEvents() {
    try {
      const response = await fetch('/api/chat-events');
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Falha ao consultar eventos.');
      document.getElementById('chat-events-output').textContent = data.events.map(e => {
        const tipo = e.type === 'private_message' ? 'privada' : 'pública';
        const estado = e.status === 'recebida_cliente' ? 'recebida pelo cliente' : e.status === 'falha_envio' ? 'falha no envio' : 'aguardando confirmação';
        return `${e.timestamp} | ${e.sender} → ${e.recipient} | ${tipo} | ${estado}`;
      }).join('\n') || 'Nenhuma mensagem encaminhada ainda.';
    } catch (error) { document.getElementById('chat-events-output').textContent = error.message; }
  }
  document.getElementById('chat-events-start').addEventListener('click', () => {
    refreshChatEvents();
    if (!chatEventsTimer) chatEventsTimer = setInterval(refreshChatEvents, 2000);
  });
  document.getElementById('chat-events-stop').addEventListener('click', () => {
    clearInterval(chatEventsTimer);
    chatEventsTimer = null;
  });
  async function refreshNat() {
    try {
      const [natResponse, eventsResponse] = await Promise.all([fetch('/api/nat'), fetch('/api/events')]);
      const nat = await natResponse.json();
      const events = await eventsResponse.json();
      document.getElementById('nat-output').textContent = `SNAT: ${nat.enabled ? 'ativo' : 'inativo'}\n${nat.command}\n\n${nat.rules}\nConexões conntrack (original e resposta):\n${nat.connections || nat.error || 'Nenhuma conexão observada.'}`;
      document.getElementById('events-output').textContent = (events.events.map(e => `${e.time} ${e.method} ${e.path} HTTP ${e.status}`).join('\n') || 'Nenhum evento administrativo.') + '\n\nRegistros LOG do kernel:\n' + (events.kernel.join('\n') || events.kernel_error || 'Nenhum pacote registrado.');
    } catch (error) { document.getElementById('nat-output').textContent = `Erro: ${error.message}`; }
  }
  for (const [id, enabled] of [['nat-on', true], ['nat-off', false]]) {
    document.getElementById(id).addEventListener('click', async () => {
      const response = await fetch('/api/nat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({enabled})});
      if (!response.ok) { const result = await response.json(); alert(result.error || 'Falha ao alterar NAT'); }
      await refreshNat();
    });
  }
  document.getElementById('nat-refresh').addEventListener('click', refreshNat);
  refreshNat();
  let currentSection = "overview";
  let cachedRules = [];
  let cachedDevices = [];
  let monitorTimer = null;
  let captureTimer = null;
  let currentCaptureId = null;

  const SECTION_TITLES = {
    overview: "Visão Geral",
    "client-config": "Configuração dos clientes",
    topology: "Topologia da Infraestrutura",
    devices: "Dispositivos e Interfaces",
    rules: "Regras de Firewall (iptables)",
    connections: "Conexões Rastreadas (conntrack)",
    monitoring: "Monitoramento de Tráfego",
    capture: "Captura de Pacotes (tcpdump)",
    diagnostics: "Ferramentas de Diagnóstico",
    experiments: "Experimentos Práticos",
    settings: "Configurações e Estado do Sistema",
  };

  function showToast(msg, type = "info") {
    const area = document.getElementById("toast-area");
    area.textContent = "";
    const div = document.createElement("div");
    div.className = `alert alert-${type}`;
    div.textContent = msg;
    area.appendChild(div);
    setTimeout(() => {
      if (area.contains(div)) area.removeChild(div);
    }, 5000);
  }

  async function apiFetch(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await resp.json();
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || `Erro HTTP ${resp.status}`);
    }
    return data;
  }

  function formatBytes(bytes) {
    const num = Number(bytes || 0);
    if (num < 1024) return `${num} B`;
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
    return `${(num / (1024 * 1024)).toFixed(2)} MB`;
  }

  function actionBadge(action) {
    const span = document.createElement("span");
    const cls = action === "ACCEPT"
      ? "badge-green"
      : action === "DROP"
        ? "badge-red"
        : action === "REJECT"
          ? "badge-amber"
          : "badge-blue";
    span.className = `badge ${cls}`;
    span.textContent = action;
    return span;
  }

  function statusBadge(status, label) {
    const span = document.createElement("span");
    const cls = status === "confirmed"
      ? "badge-green"
      : status === "unavailable"
        ? "badge-red"
        : "badge-gray";
    span.className = `badge ${cls}`;
    span.textContent = label || status;
    return span;
  }

  function switchSection(section) {
    if (!SECTION_TITLES[section]) return;
    currentSection = section;

    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.section === section);
    });
    document.querySelectorAll(".section-view").forEach((view) => {
      view.classList.toggle("active", view.id === `section-${section}`);
    });
    document.getElementById("topbar-section-title").textContent = SECTION_TITLES[section];

    refreshSection(section);
  }

  function refreshSection(section) {
    if (section === "overview") return loadOverview();
    if (section === "topology") return loadTopology(false);
    if (section === "devices") return loadDevices();
    if (section === "rules") return loadRules();
    if (section === "connections") return loadConnections();
    if (section === "monitoring") return loadMonitoring();
    if (section === "capture") return loadCaptureStatus();
    if (section === "settings") return loadSettings();
    return Promise.resolve();
  }

  /* 9.1 Visão Geral */
  async function loadOverview() {
    try {
      const data = await apiFetch("/api/overview");
      const m = data.metrics || {};
      document.getElementById("ov-rules-count").textContent = String(m.rules_total ?? 0);
      document.getElementById("ov-rules-enabled").textContent = `${m.rules_enabled ?? 0} habilitadas`;
      document.getElementById("ov-allowed-pkts").textContent = String(m.allowed_packets ?? 0);
      document.getElementById("ov-dropped-pkts").textContent = String(m.dropped_packets ?? 0);
      document.getElementById("ov-rejected-pkts").textContent = String(m.rejected_packets ?? 0);
      document.getElementById("ov-total-bytes").textContent = formatBytes(m.total_bytes ?? 0);
      document.getElementById("ov-total-pkts-sub").textContent = `${m.total_packets ?? 0} pacotes totais`;
      document.getElementById("ov-tcp-conns").textContent = String(data.established_tcp_count ?? 0);
      document.getElementById("ov-tcp-attempts").textContent = `${data.attempt_tcp_count ?? 0} tentativas (SYN)`;

      const ipFwd = data.ip_forward || {};
      const fwdEl = document.getElementById("ov-ip-forward");
      fwdEl.textContent = ipFwd.label || (ipFwd.enabled ? "Ativo (1)" : "Desativado (0)");
      fwdEl.style.color = ipFwd.enabled ? "var(--green)" : "var(--red)";

      const sideFwd = document.getElementById("sidebar-ipfwd");
      sideFwd.className = `badge ${ipFwd.enabled ? "badge-green" : "badge-red"}`;
      sideFwd.textContent = ipFwd.enabled ? "Ativo (1)" : "Desativado (0)";

      const tbody = document.getElementById("ov-interfaces-tbody");
      tbody.textContent = "";
      for (const iface of (data.interfaces || [])) {
        const tr = document.createElement("tr");
        const tdName = document.createElement("td");
        tdName.className = "mono";
        tdName.textContent = iface.name;

        const tdState = document.createElement("td");
        const stBadge = document.createElement("span");
        stBadge.className = `badge ${iface.state === "UP" ? "badge-green" : "badge-gray"}`;
        stBadge.textContent = iface.state;
        tdState.appendChild(stBadge);

        const tdRole = document.createElement("td");
        tdRole.textContent = iface.network_label || iface.role;

        const tdIp = document.createElement("td");
        tdIp.className = "mono";
        tdIp.textContent = (iface.ipv4 || []).join(", ") || "—";

        const tdMac = document.createElement("td");
        tdMac.className = "mono";
        tdMac.textContent = iface.mac || "—";

        const tdRx = document.createElement("td");
        tdRx.className = "mono";
        tdRx.textContent = `${iface.rx_packets} / ${formatBytes(iface.rx_bytes)}`;

        const tdTx = document.createElement("td");
        tdTx.className = "mono";
        tdTx.textContent = `${iface.tx_packets} / ${formatBytes(iface.tx_bytes)}`;

        tr.append(tdName, tdState, tdRole, tdIp, tdMac, tdRx, tdTx);
        tbody.appendChild(tr);
      }
      populateInterfaceDropdowns(data.interfaces || []);
    } catch (err) {
      showToast(`Falha ao carregar visão geral: ${err.message}`, "error");
    }
  }

  function populateInterfaceDropdowns(ifaces) {
    const names = ifaces.map((i) => i.name);
    for (const selectId of ["rule-in-iface", "rule-out-iface"]) {
      const sel = document.getElementById(selectId);
      const current = sel.value;
      sel.textContent = "";
      const optAny = document.createElement("option");
      optAny.value = "";
      optAny.textContent = "Qualquer";
      sel.appendChild(optAny);
      for (const name of names) {
        const opt = document.createElement("option");
        opt.value = name;
        opt.textContent = name;
        sel.appendChild(opt);
      }
      if (names.includes(current)) sel.value = current;
    }

    const capSel = document.getElementById("cap-interface");
    const capCur = capSel.value;
    capSel.textContent = "";
    const optComp = document.createElement("option");
    optComp.value = "comparative";
    optComp.textContent = "Comparar interfaces (entrada vs saída)";
    capSel.appendChild(optComp);

    const optAll = document.createElement("option");
    optAll.value = "any";
    optAll.textContent = "Todas (any)";
    capSel.appendChild(optAll);

    for (const iface of ifaces) {
      const opt = document.createElement("option");
      opt.value = iface.name;
      opt.textContent = `${iface.name} — ${iface.network_label || iface.primary_ip}`;
      capSel.appendChild(opt);
    }
    if (capCur) capSel.value = capCur;
  }

  /* 9.2 Topologia */
  async function loadTopology(verifyNow = false) {
    const btn = document.getElementById("btn-verify-topology");
    if (verifyNow) {
      btn.disabled = true;
      btn.textContent = "Verificando...";
    }
    try {
      const url = verifyNow ? "/api/topology/verify" : "/api/topology";
      const data = await apiFetch(url, verifyNow ? { method: "POST" } : {});

      document.getElementById("topo-verified-at").textContent =
        `Última verificação: ${data.last_verified_at || "Ainda não verificada"}`;

      const fw = data.firewall || {};
      const fwdBadge = document.getElementById("topo-fw-fwd-badge");
      fwdBadge.className = `badge ${fw.ip_forward ? "badge-green" : "badge-red"}`;
      fwdBadge.textContent = fw.ip_forward ? "ip_forward = 1" : "ip_forward = 0";

      const fwIfaces = document.getElementById("topo-fw-ifaces");
      fwIfaces.textContent = "";
      for (const iface of (fw.interfaces || [])) {
        const line = document.createElement("div");
        line.className = "mono";
        line.textContent = `${iface.name} (${iface.role}): ${(iface.ipv4 || []).join(", ")}`;
        fwIfaces.appendChild(line);
      }

      const srv = data.server || {};
      const srvBadge = document.getElementById("topo-srv-badge");
      srvBadge.className = `badge ${srv.online ? "badge-green" : "badge-red"}`;
      srvBadge.textContent = srv.online ? "Serviço ativo" : "Offline";

      const col = document.getElementById("topo-clients-col");
      col.textContent = "";
      for (const link of (data.links || [])) {
        const card = document.createElement("div");
        card.className = "topo-node";

        const head = document.createElement("div");
        head.style.display = "flex";
        head.style.justifyContent = "space-between";
        head.style.alignItems = "center";
        head.style.gap = "6px";

        const title = document.createElement("strong");
        title.textContent = link.client_name;
        const ipSpan = document.createElement("span");
        ipSpan.className = "mono";
        ipSpan.style.fontSize = "12px";
        ipSpan.textContent = link.client_ip;
        head.append(title, ipSpan);

        const access = document.createElement('div');
        access.className = 'mono';
        access.style.fontSize = '12px';
        access.style.marginTop = '6px';
        const clients = (fwConfig.devices || []).filter(device => device.role === 'client');
        const clientIndex = clients.findIndex(device => device.id === link.client_id);
        if (fwConfig.public_ip && fwConfig.public_port_base && clientIndex >= 0) {
          const port = Number(fwConfig.public_port_base) + clientIndex + 1;
          access.textContent = `Acesso do aluno: ${fwConfig.public_ip}:${port} (porta ${port})`;
        } else {
          access.textContent = 'Porta de acesso indisponível nesta configuração.';
        }

        const linkRow = document.createElement("div");
        linkRow.className = "topo-link-row";
        linkRow.appendChild(statusBadge(link.status, link.status_label));

        const rttTxt = document.createElement("span");
        rttTxt.className = "mono";
        rttTxt.style.color = "var(--text-muted)";
        rttTxt.textContent = link.elapsed_ms !== null && link.elapsed_ms !== undefined
          ? `${link.elapsed_ms} ms`
          : "";
        linkRow.appendChild(rttTxt);

        const detail = document.createElement("div");
        detail.style.fontSize = "11px";
        detail.style.color = "var(--text-muted)";
        detail.style.marginTop = "4px";
        detail.textContent = link.detail || "";

        card.append(head, access, linkRow, detail);
        col.appendChild(card);
      }
    } catch (err) {
      showToast(`Erro ao carregar topologia: ${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Verificar conectividade agora";
    }
  }

  /* 9.3 Dispositivos */
  async function loadDevices() {
    try {
      const data = await apiFetch("/api/devices");
      cachedDevices = data.devices || [];
      const tbody = document.getElementById("devices-tbody");
      tbody.textContent = "";

      for (const dev of cachedDevices) {
        const tr = document.createElement("tr");

        const tdName = document.createElement("td");
        tdName.innerHTML = "";
        const strong = document.createElement("strong");
        strong.textContent = dev.name;
        const small = document.createElement("div");
        small.className = "mono";
        small.style.fontSize = "11px";
        small.style.color = "var(--text-muted)";
        small.textContent = dev.id;
        tdName.append(strong, small);

        const tdIp = document.createElement("td");
        tdIp.className = "mono";
        tdIp.textContent = dev.server_side_ip ? `${dev.ip} / ${dev.server_side_ip}` : dev.ip;

        const tdNet = document.createElement("td");
        tdNet.textContent = dev.network || "—";

        const tdIfaces = document.createElement("td");
        tdIfaces.className = "mono";
        tdIfaces.textContent = (dev.interfaces || [])
          .map((i) => `${i.name}: ${(i.ipv4 || []).join(",")}`)
          .join(" | ") || "—";

        const tdGw = document.createElement("td");
        tdGw.className = "mono";
        tdGw.textContent = dev.gateway || "—";

        const tdStatus = document.createElement("td");
        tdStatus.appendChild(statusBadge(dev.connectivity_status, dev.connectivity_label));

        const tdDetail = document.createElement("td");
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-secondary btn-sm";
        btn.textContent = "Inspecionar rotas";
        btn.addEventListener("click", () => showDeviceDetail(dev));
        tdDetail.appendChild(btn);

        tr.append(tdName, tdIp, tdNet, tdIfaces, tdGw, tdStatus, tdDetail);
        tbody.appendChild(tr);
      }
    } catch (err) {
      showToast(`Erro ao consultar dispositivos: ${err.message}`, "error");
    }
  }

  function showDeviceDetail(dev) {
    const box = document.getElementById("device-detail-box");
    box.style.display = "block";
    box.textContent = "";

    const h4 = document.createElement("h4");
    h4.style.margin = "0 0 8px 0";
    h4.textContent = `Detalhes técnicos de ${dev.name} (${dev.ip})`;
    box.appendChild(h4);

    const pre = document.createElement("pre");
    pre.className = "code-block mono";
    pre.textContent = JSON.stringify(
      {
        hostname: dev.hostname || dev.id,
        interfaces: dev.interfaces,
        routes: dev.routes,
        service_status: dev.service_status || {},
      },
      null,
      2
    );
    box.appendChild(pre);
  }

  /* 9.4 Regras de Firewall */
  function collectRulePayload() {
    return {
      chain: document.getElementById("rule-chain").value,
      position: document.getElementById("rule-position").value,
      src: document.getElementById("rule-src").value.trim(),
      dst: document.getElementById("rule-dst").value.trim(),
      protocol: document.getElementById("rule-protocol").value,
      sport: document.getElementById("rule-sport").value.trim(),
      dport: document.getElementById("rule-dport").value.trim(),
      in_iface: document.getElementById("rule-in-iface").value,
      out_iface: document.getElementById("rule-out-iface").value,
      ctstate: document.getElementById("rule-ctstate").value,
      action: document.getElementById("rule-action").value,
      reject_with: document.getElementById("rule-reject-with").value,
      description: document.getElementById("rule-description").value.trim(),
    };
  }

  async function updateRulePreview() {
    const action = document.getElementById("rule-action").value;
    document.getElementById("reject-with-wrap").style.display = action === "REJECT" ? "flex" : "none";

    const payload = collectRulePayload();
    try {
      const res = await apiFetch("/api/rules/preview", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      document.getElementById("rule-cmd-preview").textContent = res.iptables_command;
    } catch (err) {
      document.getElementById("rule-cmd-preview").textContent = `# Parâmetro inválido: ${err.message}`;
    }
  }

  function resetRuleForm() {
    document.getElementById("rule-edit-id").value = "";
    document.getElementById("rule-form-title").textContent = "Nova Regra de Firewall";
    document.getElementById("btn-save-rule").textContent = "Aplicar regra no iptables";
    document.getElementById("btn-cancel-edit").style.display = "none";
    document.getElementById("rule-form").reset();
    document.getElementById("rule-chain").value = "FORWARD";
    document.getElementById("rule-action").value = "DROP";
    updateRulePreview();
  }

  function startEditRule(rule) {
    document.getElementById("rule-edit-id").value = rule.id;
    document.getElementById("rule-form-title").textContent = `Editando Regra #${rule.order} (${rule.chain})`;
    document.getElementById("btn-save-rule").textContent = "Salvar alterações";
    document.getElementById("btn-cancel-edit").style.display = "inline-flex";

    document.getElementById("rule-chain").value = rule.chain;
    document.getElementById("rule-src").value = rule.raw_src || "";
    document.getElementById("rule-dst").value = rule.raw_dst || "";
    document.getElementById("rule-protocol").value = rule.raw_protocol || "all";
    document.getElementById("rule-sport").value = rule.sport || "";
    document.getElementById("rule-dport").value = rule.dport || "";
    document.getElementById("rule-in-iface").value = rule.in_iface || "";
    document.getElementById("rule-out-iface").value = rule.out_iface || "";
    document.getElementById("rule-ctstate").value = rule.ctstate || "";
    document.getElementById("rule-action").value = rule.action;
    document.getElementById("rule-reject-with").value = rule.reject_with || "";
    document.getElementById("rule-description").value = rule.description || "";
    updateRulePreview();
  }

  function renderRulesTable(rules) {
    cachedRules = rules || [];
    const tbody = document.getElementById("rules-tbody");
    tbody.textContent = "";

    if (cachedRules.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 10;
      td.style.textAlign = "center";
      td.style.color = "var(--text-muted)";
      td.textContent = "Nenhuma regra cadastrada nas cadeias do laboratório.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    for (const r of cachedRules) {
      const tr = document.createElement("tr");
      if (!r.enabled) tr.classList.add("row-disabled");

      const tdOrder = document.createElement("td");
      tdOrder.className = "mono";
      tdOrder.textContent = String(r.order);

      const tdChain = document.createElement("td");
      tdChain.className = "mono";
      tdChain.textContent = r.chain;

      const tdSrc = document.createElement("td");
      tdSrc.className = "mono";
      tdSrc.textContent = r.src;

      const tdDst = document.createElement("td");
      tdDst.className = "mono";
      tdDst.textContent = r.dst;

      const tdProto = document.createElement("td");
      tdProto.className = "mono";
      tdProto.textContent = r.protocol;

      const tdPort = document.createElement("td");
      tdPort.className = "mono";
      tdPort.textContent = r.port_display || "Qualquer";

      const tdAction = document.createElement("td");
      tdAction.appendChild(actionBadge(r.action));
      if (r.reject_with) {
        const sub = document.createElement("div");
        sub.className = "mono";
        sub.style.fontSize = "11px";
        sub.style.color = "var(--text-muted)";
        sub.textContent = r.reject_with;
        tdAction.appendChild(sub);
      }

      const tdPkts = document.createElement("td");
      tdPkts.className = "mono";
      tdPkts.textContent = String(r.packets ?? 0);

      const tdBytes = document.createElement("td");
      tdBytes.className = "mono";
      tdBytes.textContent = formatBytes(r.bytes ?? 0);

      const tdCtrl = document.createElement("td");
      const box = document.createElement("div");
      box.className = "actions-cell";

      const mkBtn = (label, cls, onClick) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = `btn btn-sm ${cls}`;
        b.textContent = label;
        b.addEventListener("click", onClick);
        return b;
      };

      box.appendChild(mkBtn("↑", "btn-secondary", () => moveRule(r.id, "up")));
      box.appendChild(mkBtn("↓", "btn-secondary", () => moveRule(r.id, "down")));
      box.appendChild(mkBtn("Editar", "btn-secondary", () => startEditRule(r)));
      box.appendChild(
        mkBtn(r.enabled ? "Desabilitar" : "Habilitar", "btn-secondary", () =>
          toggleRule(r.id, !r.enabled)
        )
      );
      box.appendChild(mkBtn("Excluir", "btn-danger", () => deleteRule(r.id)));

      tdCtrl.appendChild(box);
      if (r.description) {
        const desc = document.createElement("div");
        desc.style.fontSize = "11px";
        desc.style.color = "var(--text-muted)";
        desc.style.marginTop = "3px";
        desc.textContent = r.description;
        tdCtrl.appendChild(desc);
      }

      tr.append(tdOrder, tdChain, tdSrc, tdDst, tdProto, tdPort, tdAction, tdPkts, tdBytes, tdCtrl);
      tbody.appendChild(tr);
    }
  }

  async function loadRules() {
    try {
      const data = await apiFetch("/api/rules");
      renderRulesTable(data.rules || []);
    } catch (err) {
      showToast(`Erro ao carregar regras: ${err.message}`, "error");
    }
  }

  async function moveRule(ruleId, direction) {
    try {
      const res = await apiFetch(`/api/rules/${ruleId}/move`, {
        method: "POST",
        body: JSON.stringify({ direction }),
      });
      renderRulesTable(res.rules || []);
      showToast(res.message || "Ordem atualizada.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function toggleRule(ruleId, enabled) {
    try {
      const res = await apiFetch(`/api/rules/${ruleId}/toggle`, {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      renderRulesTable(res.rules || []);
      showToast(res.message || "Estado da regra alterado.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function deleteRule(ruleId) {
    try {
      const res = await apiFetch(`/api/rules/${ruleId}`, { method: "DELETE" });
      renderRulesTable(res.rules || []);
      showToast(res.message || "Regra removida.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function restoreDefaultRules() {
    try {
      const res = await apiFetch("/api/rules/reset", { method: "POST" });
      renderRulesTable(res.rules || []);
      resetRuleForm();
      showToast(res.message || "Configuração inicial restaurada.", "success");
      if (currentSection !== "rules") refreshSection(currentSection);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  /* 9.5 Conexões */
  async function loadConnections() {
    const includeMgmt = document.getElementById("conn-include-mgmt").checked ? "1" : "0";
    try {
      const data = await apiFetch(`/api/connections?all=${includeMgmt}`);
      document.getElementById("conn-estab-count").textContent = String(data.established_tcp_count ?? 0);
      document.getElementById("conn-attempt-count").textContent = String(data.attempt_tcp_count ?? 0);
      document.getElementById("conn-total-count").textContent = String(data.total ?? 0);

      const tbody = document.getElementById("connections-tbody");
      tbody.textContent = "";
      const items = data.connections || [];

      if (items.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 7;
        td.style.textAlign = "center";
        td.style.color = "var(--text-muted)";
        td.textContent = "Nenhuma conexão ativa registrada no momento.";
        tr.appendChild(td);
        tbody.appendChild(tr);
        return;
      }

      for (const c of items) {
        const tr = document.createElement("tr");
        const tdSrc = document.createElement("td");
        tdSrc.className = "mono";
        tdSrc.textContent = c.src_ip;

        const tdSport = document.createElement("td");
        tdSport.className = "mono";
        tdSport.textContent = c.src_port;

        const tdDst = document.createElement("td");
        tdDst.className = "mono";
        tdDst.textContent = c.dst_ip;

        const tdDport = document.createElement("td");
        tdDport.className = "mono";
        tdDport.textContent = c.dst_port;

        const tdProto = document.createElement("td");
        tdProto.className = "mono";
        tdProto.textContent = c.protocol;

        const tdState = document.createElement("td");
        const b = document.createElement("span");
        const isEstab = c.category === "established";
        const isAttempt = c.category === "attempt";
        b.className = `badge ${isEstab ? "badge-green" : isAttempt ? "badge-amber" : "badge-gray"}`;
        const flagStr = (c.flags && c.flags.length) ? ` [${c.flags.join(",")}]` : "";
        b.textContent = `${c.state}${flagStr}`;
        tdState.appendChild(b);

        const tdTtl = document.createElement("td");
        tdTtl.className = "mono";
        tdTtl.textContent = c.ttl_sec !== null && c.ttl_sec !== undefined ? `${c.ttl_sec} s` : "—";

        tr.append(tdSrc, tdSport, tdDst, tdDport, tdProto, tdState, tdTtl);
        tbody.appendChild(tr);
      }
    } catch (err) {
      showToast(`Erro ao carregar conexões: ${err.message}`, "error");
    }
  }

  /* 9.6 Monitoramento */
  function renderLineChart(svgId, samples, series) {
    const svg = document.getElementById(svgId);
    svg.textContent = "";
    const w = 420;
    const h = 170;
    const padL = 42;
    const padR = 14;
    const padT = 16;
    const padB = 26;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;

    const ns = "http://www.w3.org/2000/svg";
    const mk = (tag, attrs) => {
      const node = document.createElementNS(ns, tag);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
      return node;
    };

    // Grade horizontal
    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      svg.appendChild(mk("line", { x1: padL, y1: y, x2: w - padR, y2: y, stroke: "#cbd5e1", "stroke-dasharray": "3 3" }));
    }

    if (!samples || samples.length === 0) {
      const txt = mk("text", { x: w / 2, y: h / 2, "text-anchor": "middle", fill: "#64748b", "font-size": "12" });
      txt.textContent = "Aguardando amostras...";
      svg.appendChild(txt);
      return;
    }

    let maxVal = 1;
    for (const s of samples) {
      for (const ser of series) {
        const v = Number(s[ser.key] || 0);
        if (v > maxVal) maxVal = v;
      }
    }

    // Eixo Y máx
    const yMaxTxt = mk("text", { x: padL - 5, y: padT + 4, "text-anchor": "end", fill: "#475569", "font-size": "10" });
    yMaxTxt.textContent = maxVal.toFixed(maxVal < 10 ? 1 : 0);
    svg.appendChild(yMaxTxt);

    const yZeroTxt = mk("text", { x: padL - 5, y: padT + plotH + 3, "text-anchor": "end", fill: "#475569", "font-size": "10" });
    yZeroTxt.textContent = "0";
    svg.appendChild(yZeroTxt);

    const n = samples.length;
    for (const ser of series) {
      const pts = samples.map((s, idx) => {
        const x = n === 1 ? padL + plotW / 2 : padL + (plotW * idx) / (n - 1);
        const val = Number(s[ser.key] || 0);
        const y = padT + plotH - (val / maxVal) * plotH;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      });
      svg.appendChild(
        mk("polyline", {
          fill: "none",
          stroke: ser.color,
          "stroke-width": "2.4",
          points: pts.join(" "),
        })
      );
    }

    // Legenda simples
    let lx = padL;
    for (const ser of series) {
      svg.appendChild(mk("rect", { x: lx, y: h - 14, width: 10, height: 10, fill: ser.color, rx: 2 }));
      const lbl = mk("text", { x: lx + 14, y: h - 5, fill: "#334155", "font-size": "11" });
      lbl.textContent = ser.label;
      svg.appendChild(lbl);
      lx += 120;
    }
  }

  async function loadMonitoring() {
    try {
      const data = await apiFetch("/api/monitoring");
      const m = data.metrics || {};
      document.getElementById("mon-total-pkts").textContent = String(m.total_packets ?? 0);
      document.getElementById("mon-total-bytes").textContent = formatBytes(m.total_bytes ?? 0);
      document.getElementById("mon-allowed-pkts").textContent = String(m.allowed_packets ?? 0);
      document.getElementById("mon-blocked-pkts").textContent = String(m.blocked_packets ?? 0);
      document.getElementById("mon-rate-pkts").textContent = `${Number(m.rate_packets_per_sec || 0).toFixed(2)} pct/s`;
      document.getElementById("mon-rate-bytes").textContent = `${Number(m.rate_bytes_per_sec || 0).toFixed(2)} B/s`;

      const hist = m.history || [];
      renderLineChart("chart-packets-svg", hist, [
        { key: "total_packets", label: "Total", color: "#1d4ed8" },
        { key: "allowed_packets", label: "Permitidos", color: "#15803d" },
        { key: "blocked_packets", label: "Bloqueados", color: "#b91c1c" },
      ]);
      renderLineChart("chart-rate-svg", hist, [
        { key: "rate_packets_per_sec", label: "Pacotes/s", color: "#d97706" },
        { key: "rate_bytes_per_sec", label: "Bytes/s", color: "#0284c7" },
      ]);
    } catch (err) {
      showToast(`Erro no monitoramento: ${err.message}`, "error");
    }
  }

  /* 9.7 Captura de Pacotes */
  function buildPacketsTable(title, packets) {
    const card = document.createElement("div");
    card.className = "card";

    const head = document.createElement("div");
    head.className = "card-header";
    const h3 = document.createElement("h3");
    h3.className = "card-title";
    h3.textContent = `${title} (${packets.length} pacote(s))`;
    head.appendChild(h3);
    card.appendChild(head);

    const wrap = document.createElement("div");
    wrap.className = "table-wrap";
    const table = document.createElement("table");
    table.innerHTML = `
      <thead>
        <tr>
          <th>Horário</th>
          <th>Interface</th>
          <th>Origem</th>
          <th>Porta Orig.</th>
          <th>Destino</th>
          <th>Porta Dest.</th>
          <th>Protocolo</th>
          <th>Flags TCP</th>
          <th>Tamanho</th>
        </tr>
      </thead>
    `;
    const tbody = document.createElement("tbody");

    if (packets.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 9;
      td.style.textAlign = "center";
      td.style.color = "var(--text-muted)";
      td.textContent = "Nenhum pacote capturado nesta interface.";
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      for (const p of packets) {
        const tr = document.createElement("tr");
        const cells = [
          p.timestamp,
          p.interface,
          p.src_ip,
          p.src_port,
          p.dst_ip,
          p.dst_port,
          p.protocol,
          p.tcp_flags,
          `${p.length} B`,
        ];
        for (const val of cells) {
          const td = document.createElement("td");
          td.className = "mono";
          td.textContent = String(val ?? "—");
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
    }

    table.appendChild(tbody);
    wrap.appendChild(table);
    card.appendChild(wrap);
    return card;
  }

  function renderCaptureStatus(cap) {
    if (!cap) return;
    currentCaptureId = cap.capture_id || cap.session_id || null;

    const badge = document.getElementById("cap-status-badge");
    badge.className = `badge ${cap.running ? "badge-green" : cap.has_capture ? "badge-blue" : "badge-gray"}`;
    badge.textContent = cap.running
      ? `Capturando (${cap.total_packets || 0} pacotes)...`
      : cap.has_capture
        ? `Concluída (${cap.total_packets || 0} pacotes)`
        : "Inativa";

    document.getElementById("btn-cap-start").disabled = Boolean(cap.running);
    document.getElementById("btn-cap-stop").disabled = !cap.running;
    document.getElementById("cap-bpf-info").textContent =
      `Filtro BPF ativo: ${cap.bpf_expression || "sem filtro"} | Interfaces: ${(cap.interfaces || []).join(", ") || "—"}`;

    const linksWrap = document.getElementById("cap-pcap-links");
    linksWrap.textContent = "";
    if (currentCaptureId && Array.isArray(cap.available_pcaps)) {
      for (const ifname of cap.available_pcaps) {
        const a = document.createElement("a");
        a.className = "btn btn-secondary btn-sm";
        a.href = `/api/captures/${encodeURIComponent(currentCaptureId)}/pcap?iface=${encodeURIComponent(ifname)}`;
        a.textContent = `Exportar PCAP (${ifname})`;
        linksWrap.appendChild(a);
      }
    }

    const container = document.getElementById("capture-results-container");
    container.textContent = "";
    if (!cap.has_capture) return;

    if (cap.mode === "comparative") {
      const grid = document.createElement("div");
      grid.className = "compare-grid";
      const roles = cap.role_interfaces || {};
      const byIface = cap.by_interface || {};
      const clientIf = roles.rede_clientes || (cap.interfaces || [])[0];
      const serverIf = roles.rede_servidor || (cap.interfaces || [])[1];
      if (clientIf) {
        grid.appendChild(buildPacketsTable(`Interface Rede Clientes (${clientIf})`, byIface[clientIf] || []));
      }
      if (serverIf) {
        grid.appendChild(buildPacketsTable(`Interface Rede Servidor (${serverIf})`, byIface[serverIf] || []));
      }
      container.appendChild(grid);
    } else {
      container.appendChild(buildPacketsTable("Pacotes Capturados", cap.packets || []));
    }

    if (!cap.running && captureTimer) {
      clearInterval(captureTimer);
      captureTimer = null;
    }
  }

  async function loadCaptureStatus() {
    try {
      const query = currentCaptureId ? `?capture_id=${encodeURIComponent(currentCaptureId)}` : "";
      const cap = await apiFetch(`/api/captures/status${query}`);
      renderCaptureStatus(cap);
    } catch (_err) {}
  }

  async function startCapture() {
    const payload = {
      interface: document.getElementById("cap-interface").value,
      ip_filter: document.getElementById("cap-ip").value.trim(),
      protocol: document.getElementById("cap-protocol").value,
      port: document.getElementById("cap-port").value.trim() || null,
      max_packets: Number(document.getElementById("cap-max-packets").value || 50),
      max_duration: Number(document.getElementById("cap-max-duration").value || 15),
    };
    try {
      const res = await apiFetch("/api/captures/start", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      renderCaptureStatus(res.capture);
      if (captureTimer) clearInterval(captureTimer);
      captureTimer = setInterval(loadCaptureStatus, 1200);
      showToast("Captura tcpdump iniciada nas interfaces do firewall.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function stopCapture() {
    try {
      const res = await apiFetch("/api/captures/stop", {
        method: "POST",
        body: JSON.stringify({ capture_id: currentCaptureId }),
      });
      if (captureTimer) {
        clearInterval(captureTimer);
        captureTimer = null;
      }
      renderCaptureStatus(res.capture);
      showToast("Captura encerrada.", "info");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  /* 9.8 Diagnóstico */
  async function runDiagnostic() {
    const tool = document.getElementById("diag-tool").value;
    const source = document.getElementById("diag-source").value;
    const target = document.getElementById("diag-target").value;
    const port = Number(document.getElementById("diag-port").value || 5000);

    const badge = document.getElementById("diag-result-badge");
    const pre = document.getElementById("diag-output-pre");
    badge.className = "badge badge-amber";
    badge.textContent = "Executando...";

    try {
      const res = await apiFetch("/api/diagnostics/run", {
        method: "POST",
        body: JSON.stringify({ tool, source, target, port }),
      });
      const out = res.result || {};
      const success = out.reachable !== undefined ? out.reachable : Boolean(out.ok);
      badge.className = `badge ${success ? "badge-green" : "badge-red"}`;
      badge.textContent = success ? "Sucesso / Acessível" : (out.status || "Falha / Indisponível");
      pre.textContent = JSON.stringify(out, null, 2);
    } catch (err) {
      badge.className = "badge badge-red";
      badge.textContent = "Erro";
      pre.textContent = err.message;
    }
  }

  /* Configurações */
  async function loadSettings() {
    try {
      const data = await apiFetch("/api/settings");
      const summary = document.getElementById("settings-summary");
      summary.textContent = "";
      const cards = [
        ["Encaminhamento IPv4", (data.ip_forward || {}).label || "—"],
        ["Sub-rede Clientes", data.client_subnet],
        ["Sub-rede Servidor", data.server_subnet],
        ["Porta Chat TCP / UDP Teste", `${data.chat_tcp_port} / ${data.diag_udp_port}`],
      ];
      for (const [lbl, val] of cards) {
        const div = document.createElement("div");
        div.className = "kpi-card";
        div.innerHTML = "";
        const l = document.createElement("div");
        l.className = "kpi-label";
        l.textContent = lbl;
        const v = document.createElement("div");
        v.className = "kpi-value mono";
        v.style.fontSize = "15px";
        v.textContent = String(val);
        div.append(l, v);
        summary.appendChild(div);
      }

      document.getElementById("settings-routes-pre").textContent = JSON.stringify(data.routes || [], null, 2);
      document.getElementById("settings-iptables-pre").textContent = data.raw_iptables || "";
    } catch (err) {
      showToast(`Erro ao carregar configurações: ${err.message}`, "error");
    }
  }

  /* Eventos */
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchSection(btn.dataset.section));
  });

  document.querySelectorAll(".exp-goto-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchSection(btn.dataset.targetSection));
  });

  document.getElementById("btn-global-refresh").addEventListener("click", () => refreshSection(currentSection));
  document.getElementById("btn-global-restore").addEventListener("click", restoreDefaultRules);
  document.getElementById("btn-verify-topology").addEventListener("click", () => loadTopology(true));
  document.getElementById("btn-refresh-devices").addEventListener("click", loadDevices);
  document.getElementById("btn-zero-counters").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/rules/zero-counters", { method: "POST" });
      renderRulesTable(res.rules || []);
      showToast(res.message || "Contadores zerados.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
  document.getElementById("btn-restore-rules").addEventListener("click", restoreDefaultRules);
  document.getElementById("btn-cancel-edit").addEventListener("click", resetRuleForm);

  document.getElementById("rule-client").addEventListener("change", (event) => {
    document.getElementById("rule-src").value = event.target.value;
    document.getElementById("rule-src").dispatchEvent(new Event("input", { bubbles: true }));
  });
  document.getElementById("rule-preset").addEventListener("change", (event) => {
    if (!event.target.value) return;
    document.getElementById("rule-chain").value = "FORWARD";
    document.getElementById("rule-position").value = "top";
    document.getElementById("rule-protocol").value = "tcp";
    document.getElementById("rule-dport").value = event.target.value === "https" ? "443" : String(window.__FW_CONFIG__.chat_tcp_port);
    document.getElementById("rule-action").value = "DROP";
    document.getElementById("rule-dport").dispatchEvent(new Event("input", { bubbles: true }));
  });
  ["rule-chain", "rule-position", "rule-src", "rule-dst", "rule-protocol", "rule-sport", "rule-dport", "rule-in-iface", "rule-out-iface", "rule-ctstate", "rule-action", "rule-reject-with"]
    .forEach((id) => {
      document.getElementById(id).addEventListener("input", updateRulePreview);
      document.getElementById(id).addEventListener("change", updateRulePreview);
    });

  document.getElementById("rule-form").addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const editId = document.getElementById("rule-edit-id").value;
    const payload = collectRulePayload();
    try {
      if (editId) {
        const res = await apiFetch(`/api/rules/${editId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        renderRulesTable(res.rules || []);
        resetRuleForm();
        showToast(res.message || "Regra atualizada.", "success");
      } else {
        const res = await apiFetch("/api/rules", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        renderRulesTable(res.rules || []);
        resetRuleForm();
        showToast(res.message || "Regra criada.", "success");
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("btn-refresh-conns").addEventListener("click", loadConnections);
  document.getElementById("conn-include-mgmt").addEventListener("change", loadConnections);
  document.getElementById("btn-refresh-mon").addEventListener("click", loadMonitoring);
  document.getElementById("btn-cap-start").addEventListener("click", startCapture);
  document.getElementById("btn-cap-stop").addEventListener("click", stopCapture);
  document.getElementById("btn-cap-refresh").addEventListener("click", loadCaptureStatus);
  document.getElementById("btn-run-diag").addEventListener("click", runDiagnostic);
  document.getElementById("btn-refresh-settings").addEventListener("click", loadSettings);

  document.getElementById("diag-tool").addEventListener("change", (evt) => {
    const tool = evt.target.value;
    const portInput = document.getElementById("diag-port");
    if (tool === "udp") portInput.value = String(fwConfig.diag_udp_port || 5001);
    if (tool === "tcp") portInput.value = String(fwConfig.chat_tcp_port || 5000);
  });

  monitorTimer = setInterval(() => {
    if (currentSection === "monitoring" && document.getElementById("mon-auto-refresh").checked) {
      loadMonitoring();
    }
  }, 2000);

  updateRulePreview();
  loadOverview();
})();
