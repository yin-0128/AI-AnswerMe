import { useState } from "react";
import type { ChatHead } from "../api";
import { groupByDate } from "../dates";
import { Icon, Logo } from "./Icon";
import { Menu } from "./Menu";

export type Theme = "light" | "dark" | "system";

interface Props {
  chats: ChatHead[] | null;
  current: string | null;
  running: string | null; // chat whose answer is being written
  config: string;
  theme: Theme;
  onTheme: (theme: Theme) => void;
  onNew: () => void;
  onOpen: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onDelete: (id: string) => void;
  onHide: () => void;
  onCloseApp: () => void;
}

export function Sidebar(props: Props) {
  const { chats, current, running } = props;
  const [query, setQuery] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const wanted = query.trim().toLowerCase();
  const found = chats?.filter((c) => c.title.toLowerCase().includes(wanted)) ?? [];
  const themes: [Theme, string, "sun" | "moon" | "monitor"][] = [
    ["light", "Light", "sun"],
    ["dark", "Dark", "moon"],
    ["system", "Same as computer", "monitor"],
  ];
  return (
    <nav className="sidebar" aria-label="Chats">
      <div className="brand">
        <Logo />
        <strong>AI-ANSWERME</strong>
        <button
          type="button"
          className="square-button"
          aria-label="Hide sidebar"
          title="Hide sidebar"
          onClick={props.onHide}
        >
          <Icon name="sidebar" />
        </button>
      </div>
      <button type="button" className="row" onClick={props.onNew}>
        <Icon name="compose" />
        New chat
      </button>
      <label className="row">
        <Icon name="search" />
        <input
          type="search"
          placeholder="Search chats"
          aria-label="Search chats"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      <div className="chats">
        {groupByDate(found).map(([name, items]) => (
          <section key={name}>
            <h2>{name}</h2>
            {items.map((chat) => (
              <div key={chat.id} className="chat" data-on={chat.id === current || undefined}>
                {renaming === chat.id ? (
                  <Rename
                    title={chat.title}
                    onDone={(title) => {
                      setRenaming(null);
                      if (title && title !== chat.title) props.onRename(chat.id, title);
                    }}
                  />
                ) : (
                  <>
                    <button
                      type="button"
                      className="name"
                      title={chat.title}
                      aria-current={chat.id === current ? "page" : undefined}
                      onClick={() => props.onOpen(chat.id)}
                    >
                      {chat.title}
                    </button>
                    {chat.id === running && <i className="dot" title="Answering" />}
                    <Menu
                      label={`Options for ${chat.title}`}
                      className="square-button"
                      items={[
                        { label: "Rename", icon: "edit", onSelect: () => setRenaming(chat.id) },
                        {
                          label: "Delete",
                          icon: "trash",
                          danger: true,
                          onSelect: () => props.onDelete(chat.id),
                        },
                      ]}
                    >
                      <Icon name="more" />
                    </Menu>
                  </>
                )}
              </div>
            ))}
          </section>
        ))}
        {chats && !found.length && (
          <p className="quiet">{wanted ? "No chats found." : "Your chats will appear here."}</p>
        )}
      </div>
      <Menu
        label="Settings"
        className="row"
        note={`Configuration: ${props.config}`}
        items={[
          ...themes.map(([id, label, icon]) => ({
            label,
            icon,
            checked: props.theme === id,
            onSelect: () => props.onTheme(id),
          })),
          { label: "Close app", icon: "power" as const, separate: true, onSelect: props.onCloseApp },
        ]}
      >
        <Icon name="settings" />
        Settings
      </Menu>
    </nav>
  );
}

function Rename({ title, onDone }: { title: string; onDone: (title: string | null) => void }) {
  const [value, setValue] = useState(title);
  return (
    <input
      autoFocus
      className="rename"
      aria-label="Chat name"
      maxLength={80}
      value={value}
      onFocus={(e) => e.target.select()}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => onDone(value.trim())}
      onKeyDown={(e) => {
        if (e.key === "Enter") onDone(value.trim());
        if (e.key === "Escape") onDone(null);
      }}
    />
  );
}
