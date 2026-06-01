const apiBase = "/api";
const RULE_FORM_STORAGE_KEY = "pec_rule_form_draft";
const RULE_CHAT_STORAGE_KEY = "pec_rule_chat_state";

let ruleDraftMessages = [];
let ruleDraftSuggestions = [];
let ruleDraftMeta = null;
let ruleCategories = [];
let emailListState = {
    emails: [],
    classificationsByEmail: new Map(),
    categories: [],
};

function showStatus(message, isError = false) {
    const banner = document.getElementById("global-status");
    if (!banner) {
        return;
    }
    banner.textContent = message;
    banner.classList.remove("hidden", "error");
    if (isError) {
        banner.classList.add("error");
    }
}

function clearStatus() {
    const banner = document.getElementById("global-status");
    if (!banner) {
        return;
    }
    banner.textContent = "";
    banner.classList.add("hidden");
    banner.classList.remove("error");
}

async function apiFetch(path, options = {}) {
    const requestOptions = { ...options };
    requestOptions.headers = {
        "Content-Type": "application/json",
        ...(options.headers || {}),
    };

    if (requestOptions.body && typeof requestOptions.body !== "string") {
        requestOptions.body = JSON.stringify(requestOptions.body);
    }

    const response = await fetch(`${apiBase}${path}`, requestOptions);
    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
        ? await response.json()
        : await response.text();

    if (!response.ok) {
        const detail = typeof payload === "object" && payload !== null ? payload.detail : payload;
        throw new Error(detail || `请求失败: ${response.status}`);
    }
    return payload;
}

function badgeClass(value, prefix) {
    return `${prefix}-${String(value || "").toLowerCase().replace(/[^a-z0-9]+/g, "_")}`;
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
}

function formatDate(value) {
    if (!value) {
        return "-";
    }
    try {
        return new Date(value).toLocaleString("zh-CN", { hour12: false });
    } catch {
        return value;
    }
}

function getCurrentPage() {
    return document.body.dataset.page || "";
}

function getQueryParam(name) {
    return new URLSearchParams(window.location.search).get(name);
}

function renderKeyValueList(target, items) {
    target.innerHTML = items
        .map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value ?? "-")}</dd>`)
        .join("");
}

async function runWithBusyButton(button, busyText, task) {
    if (!button) {
        return task();
    }
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = busyText;
    try {
        return await task();
    } finally {
        button.disabled = false;
        button.textContent = originalText;
    }
}

async function loadOverview() {
    clearStatus();
    const [emails, classifications, rules] = await Promise.all([
        apiFetch("/emails?limit=200"),
        apiFetch("/classifications?limit=200"),
        apiFetch("/rules?limit=200"),
    ]);

    const pendingCount = emails.filter((item) => ["NEW", "IMPORTED", "REVIEW_REQUIRED"].includes(item.process_status)).length;
    document.getElementById("overview-email-count").textContent = emails.length;
    document.getElementById("overview-classification-count").textContent = classifications.length;
    document.getElementById("overview-rule-count").textContent = rules.length;
    document.getElementById("overview-pending-count").textContent = pendingCount;

    const sourceSummary = classifications.reduce((accumulator, item) => {
        accumulator[item.source] = (accumulator[item.source] || 0) + 1;
        return accumulator;
    }, {});
    const container = document.getElementById("overview-source-summary");
    const entries = Object.entries(sourceSummary);
    container.innerHTML = entries.length
        ? entries.map(([key, value]) => `
            <div class="summary-item">
                <span><span class="badge ${badgeClass(key, "source")}">${escapeHtml(key)}</span></span>
                <strong>${value}</strong>
            </div>
        `).join("")
        : '<div class="empty-state">当前还没有分类结果，请先执行分类。</div>';
}

async function loadEmails() {
    clearStatus();
    const [emails, classifications, categories] = await Promise.all([
        apiFetch("/emails?limit=200"),
        apiFetch("/classifications?limit=200"),
        apiFetch("/categories?limit=200"),
    ]);
    emailListState = {
        emails,
        classificationsByEmail: new Map(classifications.map((item) => [item.email_id, item])),
        categories,
    };
    renderEmailFilterOptions();
    applyEmailFilters();
}

function renderEmailFilterOptions() {
    const statusSelect = document.getElementById("email-filter-status");
    const categorySelect = document.getElementById("email-filter-category");
    const sourceSelect = document.getElementById("email-filter-source");
    if (!statusSelect || !categorySelect || !sourceSelect) {
        return;
    }

    const currentStatus = statusSelect.value;
    const currentCategory = categorySelect.value;
    const currentSource = sourceSelect.value;
    const statuses = [...new Set(emailListState.emails.map((email) => email.process_status).filter(Boolean))]
        .sort((left, right) => left.localeCompare(right));
    const sources = [...new Set([...emailListState.classificationsByEmail.values()].map((item) => item.source).filter(Boolean))]
        .sort((left, right) => left.localeCompare(right));

    statusSelect.innerHTML = [
        '<option value="">全部状态</option>',
        ...statuses.map((status) => `<option value="${escapeHtml(status)}">${escapeHtml(status)}</option>`),
    ].join("");

    categorySelect.innerHTML = [
        '<option value="">全部分类</option>',
        '<option value="__unclassified">未生成分类</option>',
        ...emailListState.categories.map((category) => (
            `<option value="${escapeHtml(category.name)}">${escapeHtml(category.name)}</option>`
        )),
    ].join("");

    sourceSelect.innerHTML = [
        '<option value="">全部来源</option>',
        '<option value="__unclassified">未生成分类</option>',
        ...sources.map((source) => `<option value="${escapeHtml(source)}">${escapeHtml(source)}</option>`),
    ].join("");

    statusSelect.value = [...statusSelect.options].some((option) => option.value === currentStatus) ? currentStatus : "";
    categorySelect.value = [...categorySelect.options].some((option) => option.value === currentCategory) ? currentCategory : "";
    sourceSelect.value = [...sourceSelect.options].some((option) => option.value === currentSource) ? currentSource : "";
}

function applyEmailFilters() {
    const statusFilter = document.getElementById("email-filter-status")?.value || "";
    const categoryFilter = document.getElementById("email-filter-category")?.value || "";
    const sourceFilter = document.getElementById("email-filter-source")?.value || "";
    const keyword = (document.getElementById("email-filter-keyword")?.value || "")
        .trim()
        .toLocaleLowerCase();

    const filteredEmails = emailListState.emails.filter((email) => {
        const classification = emailListState.classificationsByEmail.get(email.id);
        if (statusFilter && email.process_status !== statusFilter) {
            return false;
        }
        if (categoryFilter === "__unclassified" && classification) {
            return false;
        }
        if (categoryFilter && categoryFilter !== "__unclassified" && classification?.category_name !== categoryFilter) {
            return false;
        }
        if (sourceFilter === "__unclassified" && classification) {
            return false;
        }
        if (sourceFilter && sourceFilter !== "__unclassified" && classification?.source !== sourceFilter) {
            return false;
        }
        if (!keyword) {
            return true;
        }

        const searchableText = [
            email.id,
            email.subject,
            email.sender,
            email.receiver,
            email.body,
            email.ground_truth_category,
            email.process_status,
            classification?.category_name,
            classification?.source,
            classification?.reasoning,
        ].join(" ").toLocaleLowerCase();
        return searchableText.includes(keyword);
    });

    renderEmailRows(filteredEmails);
}

function renderEmailRows(emails) {
    const tbody = document.getElementById("emails-table-body");
    const summary = document.getElementById("emails-summary");
    summary.textContent = `当前展示 ${emails.length} / ${emailListState.emails.length} 封邮件`;

    if (!emails.length) {
        tbody.innerHTML = '<tr><td colspan="10"><div class="empty-state">没有符合当前筛选条件的邮件。</div></td></tr>';
        return;
    }

    tbody.innerHTML = emails.map((email) => `
        <tr>
            <td class="center-cell">${email.id}</td>
            <td title="${escapeHtml(email.subject)}">${escapeHtml(email.subject)}</td>
            <td title="${escapeHtml(email.sender)}">${escapeHtml(email.sender)}</td>
            <td title="${escapeHtml(email.ground_truth_category || "-")}">${escapeHtml(email.ground_truth_category || "-")}</td>
            <td>${renderEmailClassificationCell(email.id)}</td>
            <td class="center-cell">${renderEmailSourceCell(email.id)}</td>
            <td class="center-cell"><span class="badge ${badgeClass(email.process_status, "status")}">${escapeHtml(email.process_status)}</span></td>
            <td class="center-cell">${escapeHtml(formatDate(email.received_at))}</td>
            <td class="center-cell"><a class="table-link" href="/ui/emails/${email.id}">查看详情</a></td>
            <td class="center-cell"><button type="button" class="tiny-button" data-email-classify="${email.id}">执行分类</button></td>
        </tr>
    `).join("");

    document.querySelectorAll("[data-email-classify]").forEach((button) => {
        button.addEventListener("click", async () => {
            const emailId = button.getAttribute("data-email-classify");
            try {
                await runWithBusyButton(button, "分类中...", async () => {
                    showStatus(`正在分类邮件 #${emailId}。若触发真实 LLM，请等待模型返回或自动回退。`);
                    await apiFetch(`/emails/${emailId}/classify`, { method: "POST" });
                    showStatus(`邮件 #${emailId} 分类完成。`);
                    await loadEmails();
                });
            } catch (error) {
                showStatus(error.message, true);
            }
        });
    });
}

function renderEmailClassificationCell(emailId) {
    const classification = emailListState.classificationsByEmail.get(emailId);
    if (!classification) {
        return '<span class="muted-text">未生成分类</span>';
    }
    return `
        <div class="email-classification-cell">
            <strong>${escapeHtml(classification.category_name || "-")}</strong>
            <small>置信度 ${escapeHtml(classification.confidence)}</small>
        </div>
    `;
}

function renderEmailSourceCell(emailId) {
    const classification = emailListState.classificationsByEmail.get(emailId);
    if (!classification) {
        return '<span class="muted-text">-</span>';
    }
    return `<span class="badge ${badgeClass(classification.source, "source")}">${escapeHtml(classification.source)}</span>`;
}

function bindEmailFilterInteractions() {
    ["email-filter-status", "email-filter-category", "email-filter-source"].forEach((id) => {
        document.getElementById(id)?.addEventListener("change", applyEmailFilters);
    });
    document.getElementById("email-filter-keyword")?.addEventListener("input", applyEmailFilters);
    document.getElementById("reset-email-filters-button")?.addEventListener("click", () => {
        document.getElementById("email-filter-status").value = "";
        document.getElementById("email-filter-category").value = "";
        document.getElementById("email-filter-source").value = "";
        document.getElementById("email-filter-keyword").value = "";
        applyEmailFilters();
    });
}

async function importImapEmails() {
    const limitInput = document.getElementById("imap-limit");
    const limit = Number(limitInput.value || 3);
    showStatus(`正在从 IMAP 只读导入最近 ${limit} 封邮件...`);
    const result = await apiFetch("/emails/import/imap", {
        method: "POST",
        body: { limit },
    });
    showStatus(`IMAP 导入完成：成功导入 ${result.imported_count} 封邮件。`);
    await loadEmails();
}

async function batchClassifyEmails() {
    const limitInput = document.getElementById("batch-limit");
    const limit = Number(limitInput?.value || 5);
    showStatus(`正在批量分类最多 ${limit} 封待处理邮件。若触发真实 LLM，耗时会随邮件数量增加...`);
    const result = await apiFetch("/emails/classify/batch", {
        method: "POST",
        body: { statuses: ["IMPORTED", "REVIEW_REQUIRED", "NEW"], limit },
    });
    showStatus(`批量分类完成：成功 ${result.processed_count} 封，失败 ${result.failed_count} 封。`);
    await loadEmails();
}

async function loadEmailDetail() {
    clearStatus();
    const emailId = document.body.dataset.emailId;
    const [email, trace, categories] = await Promise.all([
        apiFetch(`/emails/${emailId}`),
        apiFetch(`/emails/${emailId}/trace`),
        apiFetch("/categories?limit=200"),
    ]);

    renderKeyValueList(document.getElementById("email-meta"), [
        ["邮件 ID", email.id],
        ["主题", email.subject],
        ["发件人", email.sender],
        ["收件人", email.receiver],
        ["接收时间", formatDate(email.received_at)],
        ["处理状态", email.process_status],
        ["真实标签", email.ground_truth_category || "-"],
    ]);

    document.getElementById("email-body").innerHTML = `
        <strong>正文</strong>
        <p>${escapeHtml(email.body)}</p>
        <strong>附件</strong>
        <p>${escapeHtml((email.attachments || []).join(", ") || "无附件")}</p>
    `;

    renderClassificationSummary(trace.classification);
    renderCorrectionCategories(categories, trace.classification);
    renderTraceSections(trace);
    renderLogs(trace.logs || []);
    document.getElementById("trace-json").textContent = JSON.stringify(trace, null, 2);

    document.getElementById("classify-email-button").onclick = async () => {
        try {
            showStatus(`正在分类邮件 #${emailId} ...`);
            await apiFetch(`/emails/${emailId}/classify`, { method: "POST" });
            showStatus(`邮件 #${emailId} 分类完成。`);
            await loadEmailDetail();
        } catch (error) {
            showStatus(error.message, true);
        }
    };

    document.getElementById("refresh-detail-button").onclick = () => {
        loadEmailDetail().catch((error) => showStatus(error.message, true));
    };

    document.getElementById("correction-form").onsubmit = async (event) => {
        event.preventDefault();
        if (!trace.classification) {
            showStatus("当前邮件尚未生成分类结果，请先执行分类。", true);
            return;
        }

        try {
            showStatus("正在提交人工修正...");
            await apiFetch(`/classifications/${trace.classification.id}/correct`, {
                method: "POST",
                body: {
                    corrected_category_id: Number(document.getElementById("correction-category").value),
                    reasoning: document.getElementById("correction-reason").value || null,
                },
            });
            showStatus("人工修正已保存。");
            await loadEmailDetail();
        } catch (error) {
            showStatus(error.message, true);
        }
    };
}

function renderClassificationSummary(classification) {
    const container = document.getElementById("classification-summary");
    const tip = document.getElementById("correction-tip");
    if (!classification) {
        container.innerHTML = '<div class="empty-state">当前邮件尚未生成分类结果，请先点击“执行分类”。</div>';
        tip.textContent = "当前邮件尚无分类结果，请先执行分类。";
        return;
    }

    tip.textContent = `当前分类来源为 ${classification.source}，可以根据需要执行人工修正。`;
    container.innerHTML = `
        <div class="trace-card">
            <strong>${escapeHtml(classification.category_name || "-")}</strong>
            <p><span class="badge ${badgeClass(classification.source, "source")}">${escapeHtml(classification.source)}</span></p>
            <p>置信度：${classification.confidence}</p>
            <p>说明：${escapeHtml(classification.reasoning || "-")}</p>
            <p>更新时间：${escapeHtml(formatDate(classification.updated_at))}</p>
        </div>
    `;
}

function renderCorrectionCategories(categories, classification) {
    const select = document.getElementById("correction-category");
    select.innerHTML = categories.map((category) => `
        <option value="${category.id}" ${classification && category.id === classification.category_id ? "selected" : ""}>
            ${escapeHtml(category.name)}
        </option>
    `).join("");
}

function renderTraceSections(trace) {
    const ruleSection = document.getElementById("trace-rule-section");
    const decisionSection = document.getElementById("trace-decision-section");

    const matchedRules = trace.matched_rules || [];
    ruleSection.innerHTML = matchedRules.length
        ? matchedRules.map((item) => {
            const details = item.details || {};
            return `
                <div class="trace-card">
                    <strong>${escapeHtml(item.matched_rule_name || details.rule_name || "命中规则")}</strong>
                    <p>目标分类：${escapeHtml(details.category_name || "-")}</p>
                    <p>匹配字段：${escapeHtml(details.condition_type || "-")} / ${escapeHtml(details.match_method || "-")}</p>
                    <p>条件值：${escapeHtml(details.condition_value || "-")}</p>
                    <p>权重：${escapeHtml(details.weight || "-")}</p>
                </div>
            `;
        }).join("")
        : '<div class="empty-state">该邮件未命中规则，规则部分为空。</div>';

    const conflict = trace.conflict_detection || {};
    const llm = trace.llm_result || {};
    const finalDecision = trace.final_decision || {};
    decisionSection.innerHTML = `
        <div class="trace-card">
            <strong>冲突检测</strong>
            <p>${escapeHtml(conflict.message || "暂无冲突检测日志。")}</p>
        </div>
        <div class="trace-card">
            <strong>LLM 结果</strong>
            <p>${escapeHtml(llm.message || "未触发 LLM 分支。")}</p>
        </div>
        <div class="trace-card">
            <strong>最终决策</strong>
            <p>${escapeHtml(finalDecision.message || "暂无最终决策日志。")}</p>
        </div>
    `;
}

function renderLogs(logs) {
    const timeline = document.getElementById("logs-timeline");
    timeline.innerHTML = logs.length
        ? logs.map((log) => `
            <div class="timeline-item">
                <strong>${escapeHtml(log.step_name)}</strong>
                <time>${escapeHtml(formatDate(log.created_at))}</time>
                <p>${escapeHtml(log.message || "-")}</p>
            </div>
        `).join("")
        : '<div class="empty-state">当前邮件暂无日志记录。</div>';
}

async function loadClassifications() {
    clearStatus();
    const [items, emails] = await Promise.all([
        apiFetch("/classifications?limit=100"),
        apiFetch("/emails?limit=200"),
    ]);
    renderClassificationCategoryGroups(items, emails);
    const tbody = document.getElementById("classifications-table-body");
    tbody.innerHTML = items.map((item) => `
        <tr>
            <td class="center-cell">${item.id}</td>
            <td class="center-cell">${item.email_id}</td>
            <td class="center-cell">${escapeHtml(item.category_name || "-")}</td>
            <td class="center-cell"><span class="badge ${badgeClass(item.source, "source")}">${escapeHtml(item.source)}</span></td>
            <td class="center-cell">${item.confidence}</td>
            <td class="center-cell" title="${escapeHtml(item.reasoning || "-")}">${escapeHtml(item.reasoning || "-")}</td>
            <td class="center-cell">${escapeHtml(formatDate(item.updated_at))}</td>
            <td class="center-cell"><a class="table-link" href="/ui/emails/${item.email_id}">查看邮件详情</a></td>
        </tr>
    `).join("");
}

function renderClassificationCategoryGroups(classifications, emails) {
    const container = document.getElementById("classification-category-groups");
    if (!container) {
        return;
    }

    if (!classifications.length) {
        container.innerHTML = '<div class="empty-state">当前还没有分类结果，请先执行分类。</div>';
        return;
    }

    const emailMap = Object.fromEntries(emails.map((email) => [email.id, email]));
    const groups = classifications.reduce((accumulator, item) => {
        const categoryName = item.category_name || "未命名分类";
        if (!accumulator[categoryName]) {
            accumulator[categoryName] = [];
        }
        accumulator[categoryName].push(item);
        return accumulator;
    }, {});

    const sortedGroups = Object.entries(groups).sort((left, right) => {
        if (right[1].length !== left[1].length) {
            return right[1].length - left[1].length;
        }
        return left[0].localeCompare(right[0], "zh-CN");
    });

    container.innerHTML = sortedGroups.map(([categoryName, items], index) => {
        const rows = [...items].sort((left, right) => String(right.updated_at).localeCompare(String(left.updated_at)));
        return `
            <details class="category-group-card"${index === 0 ? " open" : ""}>
                <summary>
                    <div class="category-group-head">
                        <strong>${escapeHtml(categoryName)}</strong>
                        <span class="category-group-count">${items.length} 封</span>
                    </div>
                    <span class="category-group-meta">点击展开查看该分类下的邮件结果</span>
                </summary>
                <div class="category-group-list">
                    ${rows.map((item) => {
                        const email = emailMap[item.email_id] || {};
                        return `
                            <a class="category-group-item" href="/ui/emails/${item.email_id}">
                                <div class="category-group-item-head">
                                    <strong>${escapeHtml(email.subject || `邮件 #${item.email_id}`)}</strong>
                                    <span class="table-link">打开邮件详情</span>
                                </div>
                                <div class="category-group-item-meta">
                                    <span>邮件 ID ${item.email_id}</span>
                                    <span>分类 ID ${item.id}</span>
                                    <span class="badge ${badgeClass(item.source, "source")}">${escapeHtml(item.source)}</span>
                                    <span>置信度 ${item.confidence}</span>
                                </div>
                            </a>
                        `;
                    }).join("")}
                </div>
            </details>
        `;
    }).join("");
}

async function loadRulesList() {
    clearStatus();
    const [rules, categories] = await Promise.all([
        apiFetch("/rules?limit=200"),
        apiFetch("/categories?limit=200"),
    ]);
    const categoryMap = Object.fromEntries(categories.map((item) => [item.id, item.name]));

    const tbody = document.getElementById("rules-table-body");
    tbody.innerHTML = rules.map((rule) => `
        <tr>
            <td class="center-cell">${rule.id}</td>
            <td title="${escapeHtml(rule.name)}">${escapeHtml(rule.name)}</td>
            <td>${escapeHtml(categoryMap[rule.category_id] || String(rule.category_id))}</td>
            <td class="center-cell">${escapeHtml(rule.condition_type)}</td>
            <td class="center-cell">${escapeHtml(rule.match_method)}</td>
            <td title="${escapeHtml(rule.condition_value)}">${escapeHtml(rule.condition_value)}</td>
            <td class="center-cell">${rule.weight}</td>
            <td class="center-cell">${rule.priority}</td>
            <td class="center-cell"><span class="badge ${rule.is_active ? "status-classified" : "status-review_required"}">${rule.is_active ? "启用" : "停用"}</span></td>
            <td class="center-cell"><a class="tiny-button" href="/ui/rules/new?rule_id=${rule.id}">编辑</a></td>
            <td class="center-cell">
                <button type="button" class="tiny-button" data-rule-toggle="${rule.id}" data-rule-active="${rule.is_active}">
                    ${rule.is_active ? "停用" : "启用"}
                </button>
            </td>
        </tr>
    `).join("");

    document.querySelectorAll("[data-rule-toggle]").forEach((button) => {
        button.addEventListener("click", async () => {
            const ruleId = button.getAttribute("data-rule-toggle");
            const current = button.getAttribute("data-rule-active") === "true";
            try {
                showStatus(`正在切换规则 #${ruleId} 状态...`);
                await apiFetch(`/rules/${ruleId}/toggle`, {
                    method: "PATCH",
                    body: { is_active: !current },
                });
                showStatus(`规则 #${ruleId} 状态已更新。`);
                await loadRulesList();
            } catch (error) {
                showStatus(error.message, true);
            }
        });
    });

    bindRuleListPageInteractions();
}

function renderRuleCategoryOptions(categories) {
    const categorySelect = document.getElementById("rule-category");
    if (!categorySelect) {
        return;
    }
    categorySelect.innerHTML = categories.map((category) => `
        <option value="${category.id}">${escapeHtml(category.name)}</option>
    `).join("");
}

function bindRuleListPageInteractions() {
    const refreshButton = document.getElementById("refresh-rules-button");
    if (!refreshButton) {
        return;
    }
    refreshButton.onclick = () => {
        loadRulesList().catch((error) => showStatus(error.message, true));
    };
}

async function loadRuleCreatePage() {
    clearStatus();
    ruleCategories = await apiFetch("/categories?limit=200");
    renderRuleCategoryOptions(ruleCategories);
    const restoredDraft = restoreRuleFormDraft();
    restoreRuleChatState();
    renderRuleDraftChat();
    renderRuleDraftSuggestions();
    bindRuleCreatePageInteractions();

    const ruleId = Number(getQueryParam("rule_id") || "");
    if (Number.isInteger(ruleId) && ruleId > 0) {
        if (restoredDraft && Number(restoredDraft.id) === ruleId) {
            setRuleCreateState(`已恢复规则 #${ruleId} 的未保存本地草稿，确认后点击“保存规则”即可更新。`);
            return;
        }
        const rule = await apiFetch(`/rules/${ruleId}`);
        fillRuleForm(rule);
        persistRuleFormDraft();
        setRuleCreateState(`当前正在编辑规则 #${rule.id}，修改后点击“保存规则”即可更新。`);
        return;
    }

    if (restoredDraft) {
        setRuleCreateState("已恢复未保存的本地草稿，可继续编辑或直接保存。");
        return;
    }
    setRuleCreateState("当前为新建模式，可直接填写表单或先生成规则草稿。");
}

function bindRuleCreatePageInteractions() {
    const form = document.getElementById("rule-form");
    if (!form) {
        return;
    }

    form.onsubmit = saveRule;

    document.getElementById("rule-form-reset").onclick = () => {
        resetRuleForm();
        clearStatus();
        setRuleCreateState("当前为新建模式，可直接填写表单或先生成规则草稿。");
        window.history.replaceState({}, "", "/ui/rules/new");
    };

    document.querySelectorAll("#rule-form input, #rule-form select, #rule-form textarea").forEach((element) => {
        element.oninput = persistRuleFormDraft;
        element.onchange = persistRuleFormDraft;
    });

    document.getElementById("rule-draft-form").onsubmit = submitRuleDraft;
    document.getElementById("rule-draft-clear-button").onclick = () => {
        clearRuleDraftConversation();
        showStatus("规则草稿对话已清空。");
    };
}

function setRuleCreateState(message) {
    const stateNode = document.getElementById("rule-create-state");
    if (stateNode) {
        stateNode.textContent = message;
    }
}

async function saveRule(event) {
    event.preventDefault();
    const ruleId = document.getElementById("rule-id").value;
    const payload = collectRuleFormPayload();

    try {
        let savedRule;
        showStatus(ruleId ? `正在更新规则 #${ruleId} ...` : "正在创建规则...");
        if (ruleId) {
            savedRule = await apiFetch(`/rules/${ruleId}`, { method: "PUT", body: payload });
            showStatus(`规则 #${ruleId} 更新完成。`);
            fillRuleForm(savedRule);
            persistRuleFormDraft();
            setRuleCreateState(`当前正在编辑规则 #${savedRule.id}，修改后点击“保存规则”即可更新。`);
        } else {
            savedRule = await apiFetch("/rules", { method: "POST", body: payload });
            showStatus(`新规则已创建，规则 ID 为 #${savedRule.id}。`);
            resetRuleForm();
            clearRuleDraftConversation();
            setRuleCreateState("当前为新建模式，可继续创建下一条规则。");
            window.history.replaceState({}, "", "/ui/rules/new");
        }
    } catch (error) {
        showStatus(error.message, true);
    }
}

function collectRuleFormPayload() {
    return {
        name: document.getElementById("rule-name").value.trim(),
        category_id: Number(document.getElementById("rule-category").value),
        condition_type: document.getElementById("rule-condition-type").value,
        match_method: document.getElementById("rule-match-method").value,
        condition_value: document.getElementById("rule-condition-value").value.trim(),
        weight: Number(document.getElementById("rule-weight").value),
        priority: Number(document.getElementById("rule-priority").value),
        is_active: document.getElementById("rule-active").checked,
        notes: document.getElementById("rule-notes").value.trim() || null,
    };
}

function fillRuleForm(rule) {
    const categorySelect = document.getElementById("rule-category");
    document.getElementById("rule-id").value = rule.id ? String(rule.id) : "";
    document.getElementById("rule-name").value = rule.name || "";
    if (categorySelect) {
        const fallbackCategoryId = ruleCategories[0]?.id || "";
        categorySelect.value = String(rule.category_id || fallbackCategoryId);
    }
    document.getElementById("rule-condition-type").value = rule.condition_type || "subject";
    document.getElementById("rule-match-method").value = rule.match_method || "contains";
    document.getElementById("rule-condition-value").value = rule.condition_value || "";
    document.getElementById("rule-weight").value = String(rule.weight ?? 5);
    document.getElementById("rule-priority").value = String(rule.priority ?? 100);
    document.getElementById("rule-notes").value = rule.notes || "";
    document.getElementById("rule-active").checked = rule.is_active !== false;
}

function resetRuleForm() {
    document.getElementById("rule-form").reset();
    document.getElementById("rule-id").value = "";
    document.getElementById("rule-weight").value = "5";
    document.getElementById("rule-priority").value = "100";
    document.getElementById("rule-active").checked = true;
    if (ruleCategories.length) {
        document.getElementById("rule-category").value = String(ruleCategories[0].id);
    }
    localStorage.removeItem(RULE_FORM_STORAGE_KEY);
}

function persistRuleFormDraft() {
    if (getCurrentPage() !== "rule-create") {
        return;
    }
    const payload = {
        id: document.getElementById("rule-id")?.value || "",
        ...collectRuleFormPayload(),
    };
    localStorage.setItem(RULE_FORM_STORAGE_KEY, JSON.stringify(payload));
}

function restoreRuleFormDraft() {
    const raw = localStorage.getItem(RULE_FORM_STORAGE_KEY);
    if (!raw) {
        return null;
    }
    try {
        const payload = JSON.parse(raw);
        fillRuleForm(payload);
        return payload;
    } catch {
        localStorage.removeItem(RULE_FORM_STORAGE_KEY);
        return null;
    }
}

async function submitRuleDraft(event) {
    event.preventDefault();
    const textarea = document.getElementById("rule-draft-input");
    const content = textarea.value.trim();
    if (!content) {
        showStatus("请先输入你希望新建的规则描述。", true);
        return;
    }

    ruleDraftMessages.push({ role: "user", content });
    renderRuleDraftChat();
    textarea.value = "";
    persistRuleChatState();

    try {
        showStatus("正在生成规则草稿...");
        const result = await apiFetch("/rules/draft", {
            method: "POST",
            body: {
                messages: ruleDraftMessages,
                max_drafts: 3,
            },
        });
        ruleDraftMessages.push({ role: "assistant", content: result.assistant_message });
        ruleDraftSuggestions = result.drafts || [];
        ruleDraftMeta = {
            mode: result.mode,
            llm_used: result.llm_used,
        };
        renderRuleDraftChat();
        renderRuleDraftSuggestions();
        persistRuleChatState();
        showStatus(`规则草稿已生成，当前模式：${result.mode}${result.llm_used ? "（真实 LLM）" : "（Mock）"}。`);
    } catch (error) {
        showStatus(error.message, true);
    }
}

function renderRuleDraftChat() {
    const container = document.getElementById("rule-draft-chat");
    if (!container) {
        return;
    }
    if (!ruleDraftMessages.length) {
        container.innerHTML = '<div class="empty-state">你可以在这里用自然语言描述希望新建的规则，例如“请帮我创建一个学校通知规则，匹配发件人域名 campus.edu.cn，主题包含选课通知”。</div>';
        return;
    }

    container.innerHTML = ruleDraftMessages.map((message) => `
        <div class="chat-message ${message.role === "assistant" ? "assistant" : "user"}">
            <strong>${message.role === "assistant" ? "规则草稿助手" : "你"}</strong>
            <p>${escapeHtml(message.content)}</p>
        </div>
    `).join("");
}

function renderRuleDraftSuggestions() {
    const summary = document.getElementById("rule-draft-summary");
    const list = document.getElementById("rule-draft-list");
    if (!summary || !list) {
        return;
    }

    if (!ruleDraftSuggestions.length) {
        summary.innerHTML = "草稿生成后会显示在这里，你可以选择任意一条回填到规则表单。";
        list.innerHTML = "";
        return;
    }

    const modeText = ruleDraftMeta
        ? `当前生成模式：${ruleDraftMeta.mode}${ruleDraftMeta.llm_used ? "（真实 LLM）" : "（Mock）"}`
        : "";
    summary.innerHTML = `
        <div class="trace-card">
            <strong>已生成 ${ruleDraftSuggestions.length} 条草稿</strong>
            <p>${escapeHtml(modeText)}</p>
            <p>请先审核草稿内容，确认无误后点击“回填到表单”，最后再点击“保存规则”才会真正写入数据库。</p>
        </div>
    `;
    list.innerHTML = ruleDraftSuggestions.map((draft, index) => `
        <div class="trace-card">
            <strong>草稿 ${index + 1}：${escapeHtml(draft.target_category)}</strong>
            <p>匹配字段：${escapeHtml(draft.condition_type)}</p>
            <p>匹配方式：${escapeHtml(draft.match_method)}</p>
            <p>条件值：${escapeHtml(draft.condition_value)}</p>
            <p>权重：${escapeHtml(draft.weight)}，优先级：${escapeHtml(draft.priority)}</p>
            <p>备注：${escapeHtml(draft.notes || "-")}</p>
            <div class="table-actions">
                <button type="button" class="tiny-button" data-apply-draft="${index}">回填到表单</button>
            </div>
        </div>
    `).join("");

    document.querySelectorAll("[data-apply-draft]").forEach((button) => {
        button.addEventListener("click", () => {
            const index = Number(button.getAttribute("data-apply-draft"));
            applyRuleDraft(index);
        });
    });
}

function applyRuleDraft(index) {
    const draft = ruleDraftSuggestions[index];
    if (!draft) {
        return;
    }

    const fallbackCategoryId = draft.category_id
        || ruleCategories.find((category) => category.name === draft.target_category)?.id
        || ruleCategories[0]?.id
        || "";
    fillRuleForm({
        id: "",
        name: `${draft.target_category}-${draft.condition_type}-${draft.match_method}`,
        category_id: fallbackCategoryId,
        condition_type: draft.condition_type,
        match_method: draft.match_method,
        condition_value: draft.condition_value,
        weight: draft.weight,
        priority: draft.priority,
        notes: draft.notes || "",
        is_active: true,
    });
    persistRuleFormDraft();
    setRuleCreateState("当前为新建模式，你正在基于草稿编辑规则。");
    window.history.replaceState({}, "", "/ui/rules/new");
    showStatus(`草稿 ${index + 1} 已回填到规则表单，请确认后点击“保存规则”。`);
}

function clearRuleDraftConversation() {
    ruleDraftMessages = [];
    ruleDraftSuggestions = [];
    ruleDraftMeta = null;
    localStorage.removeItem(RULE_CHAT_STORAGE_KEY);
    renderRuleDraftChat();
    renderRuleDraftSuggestions();
}

function persistRuleChatState() {
    localStorage.setItem(
        RULE_CHAT_STORAGE_KEY,
        JSON.stringify({
            messages: ruleDraftMessages,
            drafts: ruleDraftSuggestions,
            meta: ruleDraftMeta,
        }),
    );
}

function restoreRuleChatState() {
    const raw = localStorage.getItem(RULE_CHAT_STORAGE_KEY);
    if (!raw) {
        ruleDraftMessages = [];
        ruleDraftSuggestions = [];
        ruleDraftMeta = null;
        return;
    }
    try {
        const parsed = JSON.parse(raw);
        ruleDraftMessages = Array.isArray(parsed.messages) ? parsed.messages : [];
        ruleDraftSuggestions = Array.isArray(parsed.drafts) ? parsed.drafts : [];
        ruleDraftMeta = parsed.meta || null;
    } catch {
        ruleDraftMessages = [];
        ruleDraftSuggestions = [];
        ruleDraftMeta = null;
        localStorage.removeItem(RULE_CHAT_STORAGE_KEY);
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const page = document.body.dataset.page;

    if (page === "overview") {
        loadOverview().catch((error) => showStatus(error.message, true));
        document.querySelector('[data-action="refresh-overview"]')?.addEventListener("click", () => {
            loadOverview().catch((error) => showStatus(error.message, true));
        });
    }

    if (page === "emails") {
        loadEmails().catch((error) => showStatus(error.message, true));
        bindEmailFilterInteractions();
        document.getElementById("refresh-emails-button")?.addEventListener("click", () => {
            loadEmails().catch((error) => showStatus(error.message, true));
        });
        document.getElementById("imap-import-button")?.addEventListener("click", () => {
            importImapEmails().catch((error) => showStatus(error.message, true));
        });
        document.getElementById("batch-classify-button")?.addEventListener("click", (event) => {
            runWithBusyButton(event.currentTarget, "批量分类中...", batchClassifyEmails)
                .catch((error) => showStatus(error.message, true));
        });
    }

    if (page === "email-detail") {
        loadEmailDetail().catch((error) => showStatus(error.message, true));
    }

    if (page === "classifications") {
        loadClassifications().catch((error) => showStatus(error.message, true));
        document.getElementById("refresh-classifications-button")?.addEventListener("click", () => {
            loadClassifications().catch((error) => showStatus(error.message, true));
        });
    }

    if (page === "rules") {
        loadRulesList().catch((error) => showStatus(error.message, true));
    }

    if (page === "rule-create") {
        loadRuleCreatePage().catch((error) => showStatus(error.message, true));
    }
});
