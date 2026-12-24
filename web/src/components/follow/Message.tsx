// What a heart could not do, over the foot of the page: the button is far from any place to say it.
import Icon from "@/components/Icon";

export function Message({ text, onClose }: { text: string; onClose: () => void }) {
  return (
    <div
      role="alert"
      className="fixed inset-x-4 bottom-6 z-40 mx-auto flex max-w-md items-center gap-3 rounded-md bg-bg-night py-2 pr-2 pl-4 text-body-sm font-bold text-text-on-night shadow-float"
    >
      <p className="flex-1">{text}</p>
      <button
        type="button"
        aria-label="Cerrar el mensaje"
        onClick={onClose}
        className="flex size-11 shrink-0 items-center justify-center rounded-md outline-hidden focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-solid focus-visible:outline-text-on-night"
      >
        <Icon name="close-outline" size={20} />
      </button>
    </div>
  );
}
