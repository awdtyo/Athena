import { BrandMark } from './Icons';

interface BrandProps {
  size?: 'default' | 'large';
}

export function Brand({ size = 'default' }: BrandProps) {
  return (
    <div className={`brand brand--${size}`}>
      <BrandMark className="brand-mark" size={size === 'large' ? 44 : 32} />
      <span className="brand-text">
        <span className="brand-name">ATHENA</span>
        <span className="brand-tagline">Private workspace</span>
      </span>
    </div>
  );
}
