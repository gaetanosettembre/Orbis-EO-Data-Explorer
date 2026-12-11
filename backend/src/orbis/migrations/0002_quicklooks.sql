-- Quicklook PNG per scene, stored in the data directory's quicklooks/ folder.
-- quicklook: NULL = not attempted yet, '' = attempted but none available, else file name.
-- quicklook_corners: JSON [[lon, lat] x 4] for top-left, top-right, bottom-right, bottom-left.
ALTER TABLE scenes ADD COLUMN quicklook TEXT;
ALTER TABLE scenes ADD COLUMN quicklook_corners TEXT;
