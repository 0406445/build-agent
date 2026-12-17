-- Aegra 使用独立 database，避免和 Control Plane 的表混在一起。
-- 仅在数据卷首次初始化时执行。
CREATE DATABASE aegra;
