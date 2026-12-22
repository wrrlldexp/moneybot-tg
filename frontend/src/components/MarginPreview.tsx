import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { Button } from "./Button";
import { Card } from "./Card";

interface Snapshot {
  wallet_start_conflicts: string[];
  margin_level: string;
  as_of: string;
  interest_hours: number | null;
  assets: Array<{ asset: string; free: string; locked: string; borrowed: string; interest: string; required: string; shortfall: string; estimated_interest?: string }>;
}

export function MarginPreview({ gridId }: { gridId: string }) {
  const query = useQuery({
    queryKey: ["isolated-preview", gridId],
    queryFn: async () => (await apiClient.get<Snapshot>(`/api/grids/${gridId}/margin-preview`)).data,
    enabled: false,
    retry: false,
  });
  return <Card className="space-y-3">
    <h2 className="text-lg font-semibold">Изолированный счёт пары</h2>
    <Button loading={query.isFetching} onClick={() => void query.refetch()}>Проверить финансирование</Button>
    {query.isError && <p role="alert">Ошибка сверки с Binance. Проверьте права ключа и доступность пары.</p>}
    {query.data && !query.isError && <>
      <p>Уровень маржи {query.data.margin_level} · {new Date(query.data.as_of).toLocaleString()}</p>
      {query.data.wallet_start_conflicts.length > 0 && <div role="alert">
        <strong>Перед новым запуском требуется сверка счёта</strong>
        <ul>{query.data.wallet_start_conflicts.map(reason => <li key={reason}>{reason}</li>)}</ul>
      </div>}
      <div className="overflow-x-auto"><table className="w-full text-left text-sm">
        <thead><tr>{["Актив", "Свободно", "В ордерах", "Долг", "Проценты", "На старт", "Дефицит"].map(label => <th className="p-2" key={label}>{label}</th>)}</tr></thead>
        <tbody>{query.data.assets.map(a => <tr key={a.asset}>{[a.asset,a.free,a.locked,a.borrowed,a.interest,a.required,a.shortfall].map((value,i) => <td className="p-2" key={i}>{value}</td>)}</tr>)}</tbody>
      </table></div>
      {query.data.interest_hours && query.data.assets.some(asset => asset.estimated_interest !== undefined) &&
        <p>Оценка процентов на дополнительный заём за {query.data.interest_hours} ч при постоянной ставке: {query.data.assets.map(a => `${a.estimated_interest} ${a.asset}`).join(" · ")}</p>}
    </>}
  </Card>;
}
