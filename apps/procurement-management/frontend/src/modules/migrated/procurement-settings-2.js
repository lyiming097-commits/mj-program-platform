// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderSettingsOptionCard = function renderSettingsOptionCard(meta) {
      const allItems = meta.get();
      const visibleItems = ctx.settingsFilteredItems(allItems, [meta.title, meta.desc]);
      if (!visibleItems.length && !ctx.settingsSearchMatches([meta.title, meta.desc])) return "";
      return `
        <div class="settings-config-card ${meta.accent || ""}">
          <div>
            <strong>${ctx.escapeHtml(meta.title)}</strong>
            <div class="muted">${ctx.escapeHtml(meta.desc)}</div>
          </div>
          <div class="settings-chip-list">
            ${visibleItems.length ? visibleItems.map(item => `
              <span class="settings-chip">
                <span>${ctx.escapeHtml(item)}</span>
                <button class="icon-button" type="button" data-settings-option-remove="${ctx.escapeHtml(meta.key)}" data-settings-option-value="${ctx.escapeHtml(item)}" title="删除${ctx.escapeHtml(item)}">×</button>
              </span>
            `).join("") : `<span class="muted">当前搜索下没有匹配项。</span>`}
          </div>
          <div class="settings-inline-form">
            <input data-settings-option-new="${ctx.escapeHtml(meta.key)}" placeholder="${ctx.escapeHtml(meta.placeholder)}">
            <button class="secondary" type="button" data-settings-option-add="${ctx.escapeHtml(meta.key)}">增加</button>
          </div>
        </div>
      `;
    };

ctx.settingsSearchMatches = function settingsSearchMatches(parts) {
      const term = String(ctx.settingsSearchTerm || "").trim().toLowerCase();
      if (!term) return true;
      return parts.filter(Boolean).join(" ").toLowerCase().includes(term);
    };

ctx.currentRequestTemplate = function currentRequestTemplate() {
      return ctx.appSettings.templates.find(template => template.id === ctx.requestTemplateId)
        || ctx.appSettings.templates[0]
        || { id: "empty", name: "未配置模板", columns: ["productName", "quantity", "note"] };
    };

ctx.selectedSettingsTemplate = function selectedSettingsTemplate() {
      const id = ctx.getComboboxValue(ctx.settingsTemplate, ctx.appSettings.templates[0]?.id || "");
      return ctx.appSettings.templates.find(template => template.id === id) || ctx.appSettings.templates[0];
    };

ctx.settingsFilteredItems = function settingsFilteredItems(items, prefixParts = []) {
      const sorted = ctx.settingsSortedUnique(items);
      const term = String(ctx.settingsSearchTerm || "").trim().toLowerCase();
      if (!term || ctx.settingsSearchMatches(prefixParts)) return sorted;
      return sorted.filter(item => item.toLowerCase().includes(term));
    };

ctx.createCombobox = function createCombobox(id) {
      const input = ctx.document.getElementById(id);
      const root = input?.closest("[data-combobox]");
      const menu = root?.querySelector(".combobox-menu");
      const toggle = root?.querySelector(".combobox-toggle");
      if (!input || !root || !menu) return null;

      let options = [];
      let visibleOptions = [];
      let activeIndex = -1;

      function setExpanded(expanded) {
        menu.hidden = !expanded;
        input.setAttribute("aria-expanded", String(expanded));
        root.classList.toggle("is-open", expanded);
      }

      function renderOptions() {
        const selectedValue = input.dataset.value || "";
        const query = selectedValue === "all" ? "" : input.value;
        const matches = options.filter(option =>
          !query || ctx.fuzzyMatches(option.label, query) || ctx.fuzzyMatches(option.value, query),
        );
        visibleOptions = matches;
        activeIndex = matches.length ? 0 : -1;
        menu.innerHTML = matches.length
          ? matches.map((option, index) => `
              <button
                class="combobox-option ${index === activeIndex ? "active" : ""}"
                type="button"
                role="option"
                aria-selected="${option.value === selectedValue}"
                data-option-index="${index}">
                ${ctx.escapeHtml(option.label)}
              </button>
            `).join("")
          : `<div class="combobox-empty">没有匹配项</div>`;
        menu.querySelectorAll("[data-option-index]").forEach(optionButton => {
          ctx.listen(optionButton, "pointerdown", event => {
            event.preventDefault();
            const option = visibleOptions[Number(optionButton.dataset.optionIndex)];
            if (option) selectOption(option);
          });
        });
      }

      function openMenu() {
        renderOptions();
        setExpanded(true);
      }

      function closeMenu() {
        setExpanded(false);
        activeIndex = -1;
      }

      function selectOption(option, emit = true) {
        input.value = option.label;
        input.dataset.value = option.value;
        closeMenu();
        if (emit) {
          input.dispatchEvent(new CustomEvent("comboboxchange", {
            bubbles: true,
            detail: { value: option.value, label: option.label },
          }));
        }
      }

      function moveActive(step) {
        if (!visibleOptions.length) return;
        activeIndex = (activeIndex + step + visibleOptions.length) % visibleOptions.length;
        menu.querySelectorAll("[data-option-index]").forEach(optionButton => {
          optionButton.classList.toggle("active", Number(optionButton.dataset.optionIndex) === activeIndex);
        });
        menu.querySelector(`[data-option-index="${activeIndex}"]`)?.scrollIntoView({ block: "nearest" });
      }

      ctx.listen(input, "focus", openMenu);
      ctx.listen(input, "click", openMenu);
      ctx.listen(input, "input", () => {
        input.dataset.value = "";
        openMenu();
        input.dispatchEvent(new CustomEvent("comboboxinput", {
          bubbles: true,
          detail: { value: input.value },
        }));
      });
      ctx.listen(input, "keydown", event => {
        if (event.key === "ArrowDown") {
          event.preventDefault();
          if (menu.hidden) openMenu();
          moveActive(1);
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          if (menu.hidden) openMenu();
          moveActive(-1);
        } else if (event.key === "Enter") {
          if (!menu.hidden && visibleOptions[activeIndex]) {
            event.preventDefault();
            selectOption(visibleOptions[activeIndex]);
          }
        } else if (event.key === "Escape") {
          closeMenu();
        } else if (event.key === "Tab") {
          closeMenu();
        }
      });
      ctx.listen(toggle, "click", () => {
        if (menu.hidden) {
          input.focus();
          openMenu();
        } else {
          closeMenu();
        }
      });
      ctx.listen(ctx.document, "pointerdown", event => {
        if (!root.contains(event.target)) closeMenu();
      });

      const api = {
        setOptions(nextOptions) {
          options = nextOptions.map(option => ({
            value: String(option.value),
            label: String(option.label),
          }));
          if (!menu.hidden) renderOptions();
        },
        setValue(value, label) {
          const normalizedValue = value === undefined || value === null ? "" : String(value);
          const option = options.find(item => item.value === normalizedValue);
          input.value = label ?? option?.label ?? normalizedValue;
          input.dataset.value = normalizedValue;
          if (!menu.hidden) renderOptions();
        },
        getValue() {
          return input.dataset.value || input.value.trim();
        },
      };
      ctx.comboboxRegistry.set(id, api);
      return api;
    };
}
