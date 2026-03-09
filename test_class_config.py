"""测试按类别置信度和动态类别配置功能"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.multi_channel_config import CommonConfig, ClassConfig
from core.detector import YOLODetector


def test_class_config_model():
    """测试类别配置模型"""
    print("\n=== 测试类别配置模型 ===")

    # 测试单个类别配置
    cc = ClassConfig(class_id=0, name="person", confidence=0.7, enabled=True)
    assert cc.class_id == 0
    assert cc.name == "person"
    assert cc.confidence == 0.7
    assert cc.enabled == True
    print("✓ ClassConfig模型工作正常")

    # 测试CommonConfig的辅助方法
    common = CommonConfig(
        detection_confidence=0.5,
        class_configs=[
            ClassConfig(class_id=0, name="person", confidence=0.7),
            ClassConfig(class_id=1, name="door", confidence=0.6),
        ],
    )

    assert common.get_class_confidence(0) == 0.7
    assert common.get_class_confidence(1) == 0.6
    assert common.get_class_confidence(99) == 0.5  # 未知类别使用全局置信度
    assert common.get_class_name(0) == "person"
    assert common.get_enabled_classes() == [0, 1]
    print("✓ CommonConfig辅助方法工作正常")


def test_detector_requires_class_configs():
    """测试检测器必须提供class_configs"""
    print("\n=== 测试检测器必须提供class_configs ===")

    try:
        # 不提供class_configs应该报错
        detector = YOLODetector(
            model_path="models/yolo_model.pt",
            confidence_threshold=0.5,
        )
        print("✗ 应该抛出ValueError")
        sys.exit(1)
    except TypeError as e:
        # TypeError: __init__() missing 1 required positional argument: 'class_configs'
        print("✓ 不提供class_configs时正确抛出TypeError")
    except ValueError as e:
        print("✓ 不提供class_configs时正确抛出ValueError")


def test_detector_with_class_configs():
    """测试带类别配置的检测器"""
    print("\n=== 测试带类别配置的检测器 ===")

    class_configs = [
        {"class_id": 0, "name": "person", "confidence": 0.7, "enabled": True},
        {"class_id": 1, "name": "door_open", "confidence": 0.5, "enabled": True},
        {"class_id": 2, "name": "warning_light", "confidence": 0.8, "enabled": False},
    ]

    detector = YOLODetector(
        model_path="models/yolo_model.pt",
        class_configs=class_configs,
        confidence_threshold=0.5,
    )

    # 测试类别名称
    assert detector.get_class_name(0) == "person"
    assert detector.get_class_name(1) == "door_open"
    assert detector.get_class_name(2) == "warning_light"

    # 测试置信度
    assert detector.get_class_confidence(0) == 0.7
    assert detector.get_class_confidence(1) == 0.5
    assert detector.get_class_confidence(2) == 0.8

    # 测试启用的类别 (类别2被禁用)
    enabled = detector.get_enabled_classes()
    assert 0 in enabled
    assert 1 in enabled
    assert 2 not in enabled

    # 测试类别名称字典
    names_dict = detector.get_class_names_dict()
    assert names_dict[0] == "person"
    assert names_dict[1] == "door_open"
    assert 2 not in names_dict  # 被禁用的类别不应包含

    print("✓ 检测器类别配置工作正常")
    print(f"  启用的类别: {enabled}")
    print(f"  类别名称: {names_dict}")


def test_config_loading():
    """测试配置加载"""
    print("\n=== 测试配置加载 ===")

    from config.multi_channel_config_manager import MultiChannelConfigManager

    # 检查配置文件是否存在
    if not os.path.exists("config_multi.json"):
        print("⚠ config_multi.json不存在，跳过配置加载测试")
        return

    manager = MultiChannelConfigManager("config_multi.json")
    config = manager.load_config()

    # 验证配置中必须有class_configs
    if not config.common.class_configs:
        print("✗ 配置中缺少class_configs")
        sys.exit(1)

    print(f"✓ 配置加载成功")
    print(f"  全局置信度: {config.common.detection_confidence}")
    print(f"  类别配置数: {len(config.common.class_configs)}")

    for cc in config.common.class_configs:
        print(
            f"    [{cc.class_id}] {cc.name}: conf={cc.confidence}, enabled={cc.enabled}"
        )


if __name__ == "__main__":
    print("开始测试按类别置信度和动态类别配置功能...")

    try:
        test_class_config_model()
        test_detector_requires_class_configs()
        test_detector_with_class_configs()
        test_config_loading()

        print("\n" + "=" * 50)
        print("✓ 所有测试通过!")
        print("=" * 50)

    except Exception as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
