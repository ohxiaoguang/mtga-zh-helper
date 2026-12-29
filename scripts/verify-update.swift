import Foundation
import CryptoKit

let keyText = try String(contentsOfFile: "config/sparkle.pub", encoding: .utf8)
let key = try Curve25519.Signing.PublicKey(rawRepresentation: Data(base64Encoded: keyText.trimmingCharacters(in: .whitespacesAndNewlines))!)
let dmg = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
guard let signature = Data(base64Encoded: CommandLine.arguments[2]),
      key.isValidSignature(signature, for: dmg) else {
    fatalError("DMG 签名与应用公钥不符")
}
print("DMG 公钥验签通过")
