import { useState } from "react";
import ChatScreen from "./components/ChatScreen";
import CustomerPicker from "./components/CustomerPicker";

const STORAGE_KEY = "multi-agent-bank-assistant.customerId";

export default function App() {
  const [customerId, setCustomerId] = useState<string | null>(() =>
    localStorage.getItem(STORAGE_KEY),
  );
  const [notice, setNotice] = useState<string | null>(null);

  function selectCustomer(id: string) {
    localStorage.setItem(STORAGE_KEY, id);
    setNotice(null);
    setCustomerId(id);
  }

  function leave(reason: string | null = null) {
    localStorage.removeItem(STORAGE_KEY);
    setNotice(reason);
    setCustomerId(null);
  }

  if (!customerId) return <CustomerPicker notice={notice} onSelect={selectCustomer} />;

  return (
    <ChatScreen
      key={customerId}
      customerId={customerId}
      onSwitchCustomer={() => leave()}
      onUnauthorized={() => leave("The API did not accept this customer. Please pick one again.")}
    />
  );
}
