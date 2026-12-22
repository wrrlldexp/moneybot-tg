import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useState } from "react";

import { listAccounts } from "../api/accounts";
import { createGrid } from "../api/grids";
import type { StrategyType } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Input } from "../components/Input";
import { Select } from "../components/Select";

const STRATEGY_LABELS: Record<StrategyType, string> = {
  simple: "Простая",
  cashflow: "Cashflow",
  adaptive: "Адаптивная",
  reverse: "Реверс",
};

export function GridCreatePage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { data: accounts = [] } = useQuery({ queryKey: ["accounts"], queryFn: listAccounts });
  const [form, setForm] = useState({
    account_id: "",
    name: "BTC Grid",
    symbol: "BTC/USDT",
    mode: "paper",
    market_mode: params.get("market") === "isolated_margin" ? "isolated_margin" : "spot",
    margin_auto_borrow: false,
    margin_min_level: "",
    margin_interest_hours: "",
    margin_max_debt_quote: "",
    strategy: "simple" as StrategyType,
    capitalization_enabled: false,
    capitalization_percent: "100",
    capitalization_max_order_quote: "",
    lot_size: "0.1",
    lot_quote: "",
    profit_step: "50",
    fee_rate: "0.001",
    grid_step: "100",
    levels_above: "3",
    levels_below: "3",
    rebuild_timeout_sec: "3600",
    adaptive_timer_sec: "15",
    cashflow_sublot_count: "1",
    cashflow_time_shift_sec: "0",
    auto_convert_to: "",
  });

  const [error, setError] = useState<string | null>(null);
  const isAdaptive = form.strategy === "adaptive";
  const isCashflow = form.strategy === "cashflow";

  const submit = async () => {
    setError(null);
    if (!form.account_id) {
      setError("Выберите аккаунт");
      return;
    }
    try {
      const grid = await createGrid({
        ...form,
        margin_auto_borrow: form.market_mode === "isolated_margin" && form.margin_auto_borrow,
        margin_min_level: form.market_mode === "isolated_margin" && form.margin_auto_borrow ? form.margin_min_level : null,
        margin_interest_hours: form.market_mode === "isolated_margin" && form.margin_auto_borrow ? form.margin_interest_hours : null,
        margin_max_debt_quote: form.market_mode === "isolated_margin" && form.margin_auto_borrow ? form.margin_max_debt_quote : null,
        lot_size: form.lot_size || null,
        lot_quote: form.lot_quote && form.lot_quote !== "0" ? form.lot_quote : null,
        levels_above: Number(form.levels_above) || 0,
        levels_below: Number(form.levels_below) || 0,
        rebuild_timeout_sec: Number(form.rebuild_timeout_sec) || 3600,
        adaptive_timer_sec: Number(form.adaptive_timer_sec) || 15,
        cashflow_sublot_count: Number(form.cashflow_sublot_count) || 1,
        cashflow_time_shift_sec: Number(form.cashflow_time_shift_sec) || 0,
        auto_convert_to: form.auto_convert_to || null,
        capitalization_percent: Number(form.capitalization_percent),
        fee_rate: Number(form.fee_rate),
        capitalization_max_order_quote: form.capitalization_max_order_quote || null,
      });
      navigate(`/grids/${grid.id}`);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: unknown } } };
      const detail = axiosErr?.response?.data?.detail;
      if (typeof detail === "string") {
        setError(detail);
      } else if (Array.isArray(detail)) {
        setError(detail.map((d: { loc?: string[]; msg?: string }) => `${(d.loc || []).join(".")}: ${d.msg}`).join("; "));
      } else {
        setError("Ошибка при создании сетки");
      }
    }
  };

  return (
    <Card className="space-y-4">
      <h1 className="text-2xl font-bold">Создать сетку</h1>
      <label className="block">Рынок
        <Select value={form.market_mode} onChange={event => setForm({ ...form, market_mode: event.target.value, account_id: "" })}>
          <option value="spot">Спот</option>
          <option value="isolated_margin">Binance Isolated Margin · черновик</option>
        </Select>
      </label>
      {form.market_mode === "isolated_margin" && <p>Сохранение параметров сетки. Маржинальный запуск пока закрыт.</p>}
      {form.market_mode === "isolated_margin" && <fieldset className="space-y-2">
        <legend>Финансирование сетки</legend>
        <label><input type="checkbox" checked={form.margin_auto_borrow} onChange={e => setForm({...form, margin_auto_borrow:e.target.checked})}/> Автозаём</label>
        {form.margin_auto_borrow && <>
          <label className="block">Максимальный долг в валюте котировки<Input value={form.margin_max_debt_quote} onChange={e=>setForm({...form,margin_max_debt_quote:e.target.value})}/></label>
          <label className="block">Минимальный уровень маржи<Input value={form.margin_min_level} onChange={e=>setForm({...form,margin_min_level:e.target.value})}/></label>
          <label className="block">Горизонт расчёта процентов, ч<Input type="number" min="1" step="1" required value={form.margin_interest_hours} onChange={e=>setForm({...form,margin_interest_hours:e.target.value})}/></label>
        </>}
      </fieldset>}
      <Input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Название" />
      <Input value={form.symbol} onChange={(event) => setForm({ ...form, symbol: event.target.value })} placeholder="Пара" />
      <Select value={form.account_id} onChange={(event) => setForm({ ...form, account_id: event.target.value })}>
        <option value="">Выбери аккаунт</option>
        {accounts.filter(account => form.market_mode === "spot" || account.exchange.toLowerCase() === "binance").map((account) => (
          <option key={account.id} value={account.id}>
            {account.name}
          </option>
        ))}
      </Select>
      <label className="flex items-center justify-between rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
        <div>
          <div className="font-medium">Капитализация</div>
          <div className="text-[10px] text-white/30">Добавлять выбранную долю прибыли к следующему BUY</div>
        </div>
        <input
          type="checkbox"
          checked={form.capitalization_enabled}
          onChange={(event) => setForm({ ...form, capitalization_enabled: event.target.checked })}
          className="h-5 w-5"
        />
      </label>
      {form.capitalization_enabled && (
        <div className="grid gap-3 md:grid-cols-2">
          <Input value={form.capitalization_percent} onChange={(event) => setForm({ ...form, capitalization_percent: event.target.value })} placeholder="Процент капитализации" />
          <Input value={form.capitalization_max_order_quote} onChange={(event) => setForm({ ...form, capitalization_max_order_quote: event.target.value })} placeholder="Максимальный ордер в quote" />
        </div>
      )}
      <Select value={form.mode} onChange={(event) => setForm({ ...form, mode: event.target.value })}>
        <option value="paper">Paper</option>
        <option value="live">Live</option>
      </Select>
      <Select value={form.strategy} onChange={(event) => setForm({ ...form, strategy: event.target.value as StrategyType })}>
        {(Object.entries(STRATEGY_LABELS) as [StrategyType, string][]).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </Select>
      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <Input value={form.lot_size} onChange={(event) => setForm({ ...form, lot_size: event.target.value })} placeholder="Lot size (базовая валюта)" />
          <div className="mt-1 text-[10px] text-white/30">Объём ордера в базовой валюте (напр. 0.00003 BTC). Используется если «Лот в USDT» пуст</div>
        </div>
        <div>
          <Input value={form.lot_quote} onChange={(event) => setForm({ ...form, lot_quote: event.target.value })} placeholder="Лот в USDT (рекомендуется)" />
          <div className="mt-1 text-[10px] text-white/30">Объём ордера в котировочной валюте (напр. 2.5 USDT). Пересчёт по курсу при каждом ордере — защита от утечки депозита</div>
        </div>
        <div>
          <Input value={form.profit_step} onChange={(event) => setForm({ ...form, profit_step: event.target.value })} placeholder="Profit step" />
          <div className="mt-1 text-[10px] text-white/30">Разница между buy и sell ценой = ваша прибыль с каждой сделки</div>
        </div>
        <div>
          <Input value={form.fee_rate} onChange={(event) => setForm({ ...form, fee_rate: event.target.value })} placeholder="Комиссия, например 0.001" />
          <div className="mt-1 text-[10px] text-white/30">Комиссия одной стороны: 0.001 = 0.1%, 0 = без комиссии</div>
        </div>
        <div>
          <Input value={form.grid_step} onChange={(event) => setForm({ ...form, grid_step: event.target.value })} placeholder="Grid step" />
          <div className="mt-1 text-[10px] text-white/30">Расстояние между уровнями ордеров. Меньше = больше сделок</div>
        </div>
        <div>
          <Input value={form.levels_above} onChange={(event) => setForm({ ...form, levels_above: event.target.value })} placeholder="Levels above" />
          <div className="mt-1 text-[10px] text-white/30">Sell-ордера выше текущей цены. 0 = только покупки</div>
        </div>
        <div>
          <Input value={form.levels_below} onChange={(event) => setForm({ ...form, levels_below: event.target.value })} placeholder="Levels below" />
          <div className="mt-1 text-[10px] text-white/30">Buy-ордера ниже текущей цены. Больше = шире покрытие</div>
        </div>
        <div>
          <Input value={form.rebuild_timeout_sec} onChange={(event) => setForm({ ...form, rebuild_timeout_sec: event.target.value })} placeholder="Rebuild timeout (сек)" />
          <div className="mt-1 text-[10px] text-white/30">Через сколько секунд пересобрать сетку при выходе цены за границу</div>
        </div>
        <div>
          <Input value={form.auto_convert_to} onChange={(event) => setForm({ ...form, auto_convert_to: event.target.value })} placeholder="Авто-конвертация прибыли (напр. USDC)" />
          <div className="mt-1 text-[10px] text-white/30">Валюта для автоматического вывода прибыли. Пусто = не конвертировать</div>
        </div>
      </div>
      {isAdaptive && (
        <>
          <h2 className="text-lg font-semibold">Адаптивные параметры</h2>
          <div>
            <Input value={form.adaptive_timer_sec} onChange={(event) => setForm({ ...form, adaptive_timer_sec: event.target.value })} placeholder="Таймер адаптации (сек)" />
            <div className="mt-1 text-[10px] text-white/30">Минимальный интервал между сдвигами подсетки</div>
          </div>
        </>
      )}
      {isCashflow && (
        <>
          <h2 className="text-lg font-semibold">Cashflow: дробление лота</h2>
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <Input value={form.cashflow_sublot_count} onChange={(event) => setForm({ ...form, cashflow_sublot_count: event.target.value })} placeholder="Количество sublot" />
              <div className="mt-1 text-[10px] text-white/30">Каждый уровень simple делится на это число независимых ордеров</div>
            </div>
            <div>
              <Input value={form.cashflow_time_shift_sec} onChange={(event) => setForm({ ...form, cashflow_time_shift_sec: event.target.value })} placeholder="Задержка между sublot, сек" />
              <div className="mt-1 text-[10px] text-white/30">Первый sublot ставится сразу, остальные — последовательно по таймеру</div>
            </div>
          </div>
        </>
      )}
      {error && <div className="text-sm text-red-300">{error}</div>}
      <Button onClick={submit}>Создать</Button>
    </Card>
  );
}
