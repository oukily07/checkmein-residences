declare module "react-signature-canvas" {
  import { Component } from "react";

  interface SignatureCanvasProps {
    penColor?: string;
    canvasProps?: React.CanvasHTMLAttributes<HTMLCanvasElement> & { className?: string };
    clearOnResize?: boolean;
    minWidth?: number;
    maxWidth?: number;
    velocityFilterWeight?: number;
    onBegin?: () => void;
    onEnd?: () => void;
  }

  export default class SignatureCanvas extends Component<SignatureCanvasProps> {
    clear(): void;
    isEmpty(): boolean;
    getTrimmedCanvas(): HTMLCanvasElement;
    getCanvas(): HTMLCanvasElement;
    toDataURL(mimeType?: string): string;
    fromDataURL(dataUrl: string, options?: { ratio?: number; width?: number; height?: number }): void;
  }
}
